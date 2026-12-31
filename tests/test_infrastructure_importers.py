from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from impactgraph_resilience.cli import app
from impactgraph_resilience.importers import (
    available_importers,
    inspect_kubernetes,
    inspect_terraform,
)
from impactgraph_resilience.loader import ModelLoadError, load_architecture
from impactgraph_resilience.models import Architecture, Component

runner = CliRunner()


def test_kubernetes_import_builds_reviewable_service_and_ingress_relationships(tmp_path: Path):
    manifest = tmp_path / "cluster.yaml"
    manifest.write_text(
        """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api
  namespace: shop
spec:
  template:
    metadata:
      labels:
        app: api
    spec:
      containers:
        - name: api
          image: example/api:1.2
          readinessProbe:
            httpGet:
              path: /ready
              port: 8080
---
apiVersion: v1
kind: Service
metadata:
  name: api
  namespace: shop
spec:
  selector:
    app: api
  ports:
    - port: 80
      targetPort: 8080
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: public
  namespace: shop
spec:
  rules:
    - http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: api
                port:
                  number: 80
""",
        encoding="utf-8",
    )

    architecture, report = inspect_kubernetes(manifest)
    workload = next(item for item in architecture.components if item.name == "Deployment shop/api")
    service = next(item for item in architecture.components if item.name == "Service shop/api")
    ingress = next(item for item in architecture.components if item.name == "Ingress shop/public")

    assert "k8s-image:example/api:1.2" in workload.tags
    assert "k8s-probe:readinessProbe" in workload.tags
    assert any(group.consumer == service.id and workload.id in group.providers for group in architecture.dependency_groups)
    assert any(group.consumer == ingress.id and service.id in group.providers for group in architecture.dependency_groups)
    assert all(group.provenance == "inferred" for group in architecture.dependency_groups)
    assert report["resources_imported"] == 3
    assert report["dependency_groups_inferred"] == 2


def test_kubernetes_import_detects_literal_service_url_in_container_env(tmp_path: Path):
    manifest = tmp_path / "app.yaml"
    manifest.write_text(
        """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
spec:
  template:
    metadata:
      labels: {app: web}
    spec:
      containers:
        - name: web
          image: example/web
          env:
            - name: API_URL
              value: http://api.default.svc.cluster.local:8080
---
apiVersion: v1
kind: Service
metadata:
  name: api
spec:
  selector: {app: api}
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api
spec:
  template:
    metadata:
      labels: {app: api}
    spec:
      containers:
        - name: api
          image: example/api
""",
        encoding="utf-8",
    )
    architecture, _ = inspect_kubernetes(manifest)
    web = next(item for item in architecture.components if item.name == "Deployment default/web")
    api = next(item for item in architecture.components if item.name == "Service default/api")
    assert any(group.consumer == web.id and api.id in group.providers for group in architecture.dependency_groups)


def test_kubernetes_import_rejects_duplicate_resource_identity(tmp_path: Path):
    manifest = tmp_path / "duplicate.yaml"
    manifest.write_text(
        """
apiVersion: v1
kind: Service
metadata: {name: api}
---
apiVersion: v1
kind: Service
metadata: {name: api}
""",
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError, match="Duplicate Kubernetes resource"):
        inspect_kubernetes(manifest)


def test_kubernetes_import_rejects_unsupported_only_documents(tmp_path: Path):
    manifest = tmp_path / "unsupported.yaml"
    manifest.write_text(
        "apiVersion: v1\nkind: ConfigMap\nmetadata: {name: settings}\n",
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError, match="No supported Kubernetes resources"):
        inspect_kubernetes(manifest)


def test_terraform_import_flattens_modules_and_does_not_promote_ordering_edges(tmp_path: Path):
    source = tmp_path / "plan.json"
    source.write_text(json.dumps({
        "format_version": "1.2",
        "planned_values": {
            "root_module": {
                "resources": [
                    {
                        "address": "aws_db_instance.primary",
                        "type": "aws_db_instance",
                        "provider_name": "registry.terraform.io/hashicorp/aws",
                    },
                ],
                "child_modules": [{
                    "resources": [
                        {
                            "address": "module.cache.aws_elasticache_cluster.main",
                            "type": "aws_elasticache_cluster",
                            "provider_name": "registry.terraform.io/hashicorp/aws",
                            "depends_on": ["aws_db_instance.primary"],
                        }
                    ],
                    "child_modules": [],
                }],
            },
        },
    }), encoding="utf-8")

    architecture, report = inspect_terraform(source)
    assert len(architecture.components) == 2
    assert {item.kind for item in architecture.components} == {"database", "cache"}
    assert architecture.dependency_groups == []
    assert report["ordering_dependencies_found"] == 1
    assert any("not proof of runtime availability dependencies" in warning for warning in report["warnings"])


def test_terraform_import_rejects_duplicate_json_keys(tmp_path: Path):
    source = tmp_path / "duplicate.json"
    source.write_text(
        '{"planned_values":{"root_module":{"resources":[]}},"planned_values":{}}',
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError, match="Duplicate JSON object key"):
        inspect_terraform(source)


def test_terraform_import_rejects_json_without_managed_resources(tmp_path: Path):
    source = tmp_path / "empty.json"
    source.write_text(
        '{"planned_values":{"root_module":{"resources":[{"mode":"data","address":"data.aws_region.current","type":"aws_region"}]}}}',
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError, match="No managed Terraform resources"):
        inspect_terraform(source)


def test_generic_import_command_writes_model_and_review_report(tmp_path: Path):
    source = tmp_path / "k8s.yaml"
    source.write_text(
        "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: api}\nspec: {template: {metadata: {labels: {app: api}}, spec: {containers: [{name: api, image: api}]}}}\n",
        encoding="utf-8",
    )
    output = tmp_path / "output" / "architecture.yaml"
    review = tmp_path / "output" / "review.json"

    result = runner.invoke(app, [
        "import", "kubernetes", str(source),
        "--output", str(output),
        "--review-output", str(review),
    ])

    assert result.exit_code == 0, result.stdout
    imported = load_architecture(output)
    assert imported.components[0].name == "Deployment default/api"
    assert json.loads(review.read_text(encoding="utf-8"))["resources_imported"] == 1


def test_importer_registry_exposes_builtins_and_rejects_unknown_name(tmp_path: Path):
    assert {"docker-compose", "kubernetes", "terraform"} <= set(available_importers())
    source = tmp_path / "empty.yaml"
    source.write_text("services: {}\n", encoding="utf-8")
    from impactgraph_resilience.importers import inspect_importer

    with pytest.raises(ModelLoadError, match="Unknown importer"):
        inspect_importer("missing", source)



def test_importer_plugin_entry_point_accepts_an_importer_class(tmp_path: Path, monkeypatch):
    from impactgraph_resilience.importers import base as importer_base
    from impactgraph_resilience.importers import inspect_importer

    source = tmp_path / "source.txt"
    source.write_text("fixture", encoding="utf-8")

    class FixturePlugin:
        def inspect(self, source_path: Path):
            assert source_path == source
            return Architecture(components=[Component(id="plugin-component")]), {
                "source": source_path.name,
                "warnings": [],
            }

    class EntryPoint:
        name = "fixture"

        def load(self):
            return FixturePlugin

    monkeypatch.setattr(importer_base, "entry_points", lambda group: [EntryPoint()])
    assert "fixture" in available_importers()
    architecture, review = inspect_importer("fixture", source)
    assert architecture.components[0].id == "plugin-component"
    assert review["source"] == "source.txt"


def test_importer_plugin_rejects_an_invalid_contract(tmp_path: Path, monkeypatch):
    from impactgraph_resilience.importers import base as importer_base
    from impactgraph_resilience.importers import inspect_importer

    source = tmp_path / "source.txt"
    source.write_text("fixture", encoding="utf-8")

    class EntryPoint:
        name = "invalid-fixture"

        def load(self):
            return lambda source_path: {"not": "an architecture"}

    monkeypatch.setattr(importer_base, "entry_points", lambda group: [EntryPoint()])
    with pytest.raises(ModelLoadError, match="must return"):
        inspect_importer("invalid-fixture", source)


def test_importer_plugin_rejects_duplicate_entry_point_names(tmp_path: Path, monkeypatch):
    from impactgraph_resilience.importers import base as importer_base
    from impactgraph_resilience.importers import inspect_importer

    source = tmp_path / "source.txt"
    source.write_text("fixture", encoding="utf-8")

    class EntryPoint:
        name = "duplicate-fixture"

        def load(self):
            return lambda source_path: (Architecture(components=[Component(id="plugin")]), {})

    monkeypatch.setattr(
        importer_base,
        "entry_points",
        lambda group: [EntryPoint(), EntryPoint()],
    )
    with pytest.raises(ModelLoadError, match="Multiple installed plugins"):
        inspect_importer("duplicate-fixture", source)


def test_terraform_import_rejects_json_exceeding_structural_nesting_limit(tmp_path: Path):
    source = tmp_path / "deeply-nested.json"
    nested = "[" * 110 + "0" + "]" * 110
    source.write_text(
        '{"planned_values":{"root_module":{"resources":[],"ignored":' + nested + "}}}",
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError, match="maximum nesting depth"):
        inspect_terraform(source)


def test_terraform_import_normalizes_json_parser_recursion_errors(tmp_path: Path, monkeypatch):
    from impactgraph_resilience.importers import terraform as terraform_importer

    source = tmp_path / "parser-depth.json"
    source.write_text('{"planned_values":{"root_module":{"resources":[]}}}', encoding="utf-8")

    def raise_recursion_error(*args, **kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(terraform_importer.json, "loads", raise_recursion_error)
    with pytest.raises(ModelLoadError, match="maximum recursion depth"):
        inspect_terraform(source)


def test_terraform_nesting_scanner_ignores_brackets_inside_escaped_json_strings(tmp_path: Path):
    source = tmp_path / "string-brackets.json"
    payload = {
        "planned_values": {
            "root_module": {
                "resources": [{
                    "address": "aws_instance.api",
                    "type": "aws_instance",
                    "provider_name": "registry.terraform.io/hashicorp/aws",
                }],
                "child_modules": [],
                "ignored": 'quote: " and escaped slash: \\ and brackets: ' + "[" * 120 + "}",
            },
        },
    }
    source.write_text(json.dumps(payload), encoding="utf-8")

    architecture, report = inspect_terraform(source)

    assert len(architecture.components) == 1
    assert report["managed_resources_imported"] == 1

