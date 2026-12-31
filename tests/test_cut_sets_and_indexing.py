from pathlib import Path

from tests_helpers.asgi_client import SyncASGITestClient as TestClient

from impactgraph_resilience.api import create_app
from impactgraph_resilience.cut_sets import find_minimal_cut_sets
from impactgraph_resilience.graph import find_path
from impactgraph_resilience.indexing import ArchitectureIndex
from impactgraph_resilience.models import Architecture

ROOT = Path(__file__).resolve().parents[1]


def quorum_architecture() -> Architecture:
    return Architecture.model_validate({
        "version": 1,
        "system": {"id": "quorum", "name": "Quorum example"},
        "components": [
            {"id": "provider-a", "failure_domain": "zone-a"},
            {"id": "provider-b", "failure_domain": "zone-b"},
            {"id": "provider-c", "failure_domain": "zone-c"},
            {"id": "checkout", "kind": "capability", "criticality": "critical"},
        ],
        "failure_domains": [
            {"id": "region-a", "kind": "region"},
            {"id": "zone-a", "kind": "zone", "parent_id": "region-a"},
            {"id": "zone-b", "kind": "zone", "parent_id": "region-a"},
            {"id": "zone-c", "kind": "zone", "parent_id": "region-a"},
        ],
        "dependency_groups": [{
            "id": "checkout-quorum", "consumer": "checkout",
            "providers": ["provider-a", "provider-b", "provider-c"],
            "mode": "quorum", "min_available": 2,
        }],
    })


def test_index_builds_effective_domains_and_dependency_indexes_once():
    index = ArchitectureIndex.build(quorum_architecture())
    assert index.groups_by_consumer["checkout"][0].id == "checkout-quorum"
    assert index.effective_failure_domains("provider-a") == ("region-a", "zone-a")
    assert index.consumers_by_provider["provider-a"] == ("checkout",)


def test_path_reconstruction_uses_parent_links_and_returns_shortest_path():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": item} for item in ("a", "b", "c", "d", "target")],
        "dependency_groups": [
            {"id": "a-b", "consumer": "a", "providers": ["b"]},
            {"id": "b-c", "consumer": "b", "providers": ["c"]},
            {"id": "c-target", "consumer": "c", "providers": ["target"]},
            {"id": "a-d", "consumer": "a", "providers": ["d"]},
            {"id": "d-target", "consumer": "d", "providers": ["target"]},
        ],
    })
    assert find_path(architecture, "a", "target") == ["a", "d", "target"]
    assert find_path(architecture, "a", "a") == ["a"]
    assert find_path(architecture, "target", "missing") is None


def test_quorum_minimal_cut_sets_are_exact_and_inclusion_minimal():
    result = find_minimal_cut_sets(quorum_architecture(), max_order=3, max_scenarios=100)
    assert result["supported"] is True
    assert result["complete"] is True
    assert result["scenarios_evaluated"] == 7  # baseline + three single faults + three minimal pairs
    assert result["cut_sets"] == [
        {"capability": "checkout", "components": ["provider-a", "provider-b"], "order": 2},
        {"capability": "checkout", "components": ["provider-a", "provider-c"], "order": 2},
        {"capability": "checkout", "components": ["provider-b", "provider-c"], "order": 2},
    ]
    assert result["failure_importance"][0]["capability_count"] == 1
    assert all("probability" not in item for item in result["failure_importance"])


def test_cut_set_budget_marks_result_incomplete_instead_of_claiming_completeness():
    result = find_minimal_cut_sets(quorum_architecture(), max_order=3, max_scenarios=2)
    assert result["complete"] is False
    assert result["reason"]


def test_cut_set_api_endpoint_returns_bounded_results():
    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    client = TestClient(create_app(model_path))
    response = client.post("/api/v1/cut-sets?max_order=2&max_scenarios=100")
    assert response.status_code == 200
    assert response.json()["supported"] is True
    assert client.post("/api/v1/cut-sets?max_order=5").status_code == 422


def test_api_rejects_missing_remote_token():
    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    client = TestClient(create_app(model_path, api_token="x" * 32))
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/architecture").status_code == 401
    assert client.get("/api/v1/architecture", headers={"Authorization": f"Bearer {'x' * 32}"}).status_code == 200


def test_api_enforces_request_body_limit():
    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    client = TestClient(create_app(model_path))
    response = client.post(
        "/api/v1/simulate",
        content=b" " * (2 * 1024 * 1024 + 1),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_cli_cut_set_command_emits_machine_readable_json():
    import json

    from typer.testing import CliRunner

    from impactgraph_resilience.cli import app

    runner = CliRunner()
    response = runner.invoke(app, [
        "cut-sets", "--model", str(ROOT / "examples/ecommerce/impactgraph.yaml"),
        "--max-order", "2", "--max-scenarios", "500", "--format", "json",
    ])
    assert response.exit_code == 0, response.stdout
    result = json.loads(response.stdout)
    assert result["supported"] is True
    assert "cut_sets" in result


def test_compose_import_review_reports_ignored_semantics(tmp_path):
    from impactgraph_resilience.importers import inspect_docker_compose

    compose = tmp_path / "compose.yaml"
    compose.write_text(
        "name: review-demo\nservices:\n  api:\n    depends_on: [db]\n    volumes: [data:/var/lib/app]\n    healthcheck:\n      test: [CMD, curl, -f, http://localhost/health]\n  db:\n    image: postgres\nvolumes:\n  data: {}\nnetworks:\n  private: {}\n",
        encoding="utf-8",
    )
    architecture, report = inspect_docker_compose(compose)
    api_component = next(item for item in architecture.components if item.name == "api")
    assert "compose-volume:data" in api_component.tags
    assert report["services_imported"] == 2
    assert report["startup_relationships_imported"] == 1
    assert any("Volume mounts" in warning for warning in report["warnings"])
    assert any("Healthcheck" in warning for warning in report["warnings"])


def test_cut_set_report_shape_is_stable_when_no_critical_capabilities_exist():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "worker", "kind": "service"}],
        "dependency_groups": [],
    })
    result = find_minimal_cut_sets(architecture)
    assert result["complete"] is True
    assert result["critical_capabilities"] == []
    assert result["assumptions"]
    assert "scope" in result


def test_cut_set_report_shape_is_stable_when_dependency_cycles_are_unsupported():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "service-a", "kind": "service"},
            {"id": "service-b", "kind": "service"},
            {"id": "checkout", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [
            {"id": "a-b", "consumer": "service-a", "providers": ["service-b"]},
            {"id": "b-a", "consumer": "service-b", "providers": ["service-a"]},
            {"id": "checkout-a", "consumer": "checkout", "providers": ["service-a"]},
        ],
    })
    result = find_minimal_cut_sets(architecture)
    assert result["supported"] is False
    assert result["complete"] is False
    assert result["assumptions"]
    assert "scope" in result


def test_cut_set_combination_budget_marks_result_incomplete():
    result = find_minimal_cut_sets(
        quorum_architecture(), max_order=3, max_scenarios=100, max_combinations=1,
    )
    assert result["complete"] is False
    assert result["combinations_considered"] == 1
    assert "combination" in result["reason"].lower()


def test_cut_sets_skip_search_when_all_critical_capabilities_are_unavailable_at_baseline():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "database", "kind": "database"},
            {"id": "checkout", "kind": "capability", "criticality": "critical", "initial_state": "UNAVAILABLE"},
        ],
        "dependency_groups": [{"id": "checkout-db", "consumer": "checkout", "providers": ["database"]}],
    })
    result = find_minimal_cut_sets(architecture, max_combinations=1)
    assert result["complete"] is True
    assert result["scenarios_evaluated"] == 1
    assert result["combinations_considered"] == 0
    assert result["baseline_unavailable_capabilities"] == ["checkout"]


def test_remote_api_hides_interactive_docs_and_openapi_when_token_is_enabled():
    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    client = TestClient(create_app(model_path, api_token="x" * 32))
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1/health").status_code == 200


def test_remote_api_rejects_short_bearer_tokens():
    import pytest

    model_path = ROOT / "examples/ecommerce/impactgraph.yaml"
    with pytest.raises(ValueError, match="at least 32 characters"):
        create_app(model_path, api_token="too-short")


def test_compose_import_preserves_long_form_volume_and_secret_config_references(tmp_path):
    from impactgraph_resilience.importers import import_docker_compose

    compose = tmp_path / "compose.yaml"
    compose.write_text(
        "services:\n  api:\n    volumes:\n      - type: volume\n        source: shared-data\n        target: /data\n      - type: bind\n        source: ./config\n        target: /etc/app\n    secrets:\n      - source: api-secret\n        target: /run/secrets/api-secret\n    configs: [app-config]\nsecrets:\n  api-secret: {}\nconfigs:\n  app-config: {}\nvolumes:\n  shared-data: {}\n",
        encoding="utf-8",
    )
    architecture = import_docker_compose(compose)
    tags = set(architecture.components[0].tags)
    assert "compose-volume:shared-data" in tags
    assert "compose-mount-type:volume" in tags
    assert "compose-mount-type:bind" in tags
    assert "compose-bind-mount:declared" in tags
    assert "compose-secret:api-secret" in tags
    assert "compose-config:app-config" in tags


def test_cut_set_budget_validation_rejects_non_positive_values():
    import pytest

    architecture = quorum_architecture()
    with pytest.raises(ValueError, match="max_combinations"):
        find_minimal_cut_sets(architecture, max_combinations=0)
    with pytest.raises(ValueError, match="max_scenarios"):
        find_minimal_cut_sets(architecture, max_scenarios=0)


def test_compose_import_rejects_invalid_top_level_maps_and_replica_values(tmp_path):
    import pytest

    from impactgraph_resilience.importers import import_docker_compose
    from impactgraph_resilience.loader import ModelLoadError

    invalid_networks = tmp_path / "invalid-networks.yaml"
    invalid_networks.write_text("services:\n  api: {}\nnetworks: [not-a-map]\n", encoding="utf-8")
    with pytest.raises(ModelLoadError, match="top-level networks"):
        import_docker_compose(invalid_networks)

    invalid_replicas = tmp_path / "invalid-replicas.yaml"
    invalid_replicas.write_text("services:\n  api:\n    deploy:\n      replicas: -1\n", encoding="utf-8")
    with pytest.raises(ModelLoadError, match="non-negative integer"):
        import_docker_compose(invalid_replicas)


def test_cli_remote_bind_rejects_short_token_before_starting_server(monkeypatch):
    from typer.testing import CliRunner

    from impactgraph_resilience.cli import app

    monkeypatch.setenv("IMPACTGRAPH_API_TOKEN", "short")
    response = CliRunner().invoke(app, [
        "serve", "--model", str(ROOT / "examples/ecommerce/impactgraph.yaml"),
        "--host", "0.0.0.0", "--allow-remote",
    ])
    assert response.exit_code == 2
    assert "at least 32 characters" in response.stdout


def test_cut_set_api_rejects_excessive_combination_budget():
    client = TestClient(create_app(ROOT / "examples/ecommerce/impactgraph.yaml"))
    response = client.post("/api/v1/cut-sets?max_combinations=50001")
    assert response.status_code == 422


def test_cut_set_cli_returns_incomplete_exit_code_when_combination_budget_is_exhausted(tmp_path):
    import json

    from typer.testing import CliRunner

    from impactgraph_resilience.cli import app

    output = tmp_path / "partial-cut-sets.json"
    response = CliRunner().invoke(app, [
        "cut-sets", "--model", str(ROOT / "examples/ecommerce/impactgraph.yaml"),
        "--max-order", "3", "--max-scenarios", "500",
        "--max-combinations", "1", "--format", "json", "--output", str(output),
    ])
    assert response.exit_code == 3
    assert output.exists()
    assert json.loads(output.read_text(encoding="utf-8"))["complete"] is False
