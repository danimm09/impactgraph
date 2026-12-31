from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml
from tests_helpers.asgi_client import SyncASGITestClient as TestClient

from impactgraph_resilience import __version__
from impactgraph_resilience.analysis import analyze_architecture
from impactgraph_resilience.api import API_VERSION, create_app
from impactgraph_resilience.diff import diff_architectures
from impactgraph_resilience.models import Architecture


def _architecture(*, failure_domains: list[dict] | None = None,
                  provider_domains: list[str] | None = None) -> Architecture:
    return Architecture.model_validate({
        "version": 1,
        "failure_domains": failure_domains or [],
        "components": [
            {
                "id": "payment-provider",
                "kind": "external",
                "failure_domains": provider_domains or [],
            },
            {
                "id": "purchase-capability",
                "kind": "capability",
                "criticality": "critical",
            },
        ],
        "dependency_groups": [{
            "id": "purchase-requires-payment",
            "consumer": "purchase-capability",
            "providers": ["payment-provider"],
            "mode": "all",
            "on_below_threshold": "fail_closed",
        }],
    })


def test_api_health_version_matches_installed_package_version():
    client = TestClient(create_app_from_model())

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert API_VERSION == __version__
    assert response.json()["version"] == __version__


def create_app_from_model():
    root = Path(__file__).resolve().parents[1]
    return create_app(root / "examples/ecommerce/impactgraph.yaml")


def test_citation_metadata_version_matches_package_version():
    citation = yaml.safe_load((Path(__file__).resolve().parents[1] / "CITATION.cff").read_text(encoding="utf-8"))
    assert citation["version"] == __version__


def test_diff_does_not_compare_failure_domain_present_only_in_after_architecture():
    before = _architecture()
    after = _architecture(
        failure_domains=[{"id": "new-zone", "kind": "zone"}],
        provider_domains=["new-zone"],
    )

    result = diff_architectures(before, after)

    resilience = result["resilience"]
    assert resilience["simulation_comparison_supported"] is True
    assert resilience["compared_failure_domains"] == 0
    assert resilience["uncompared_failure_domains"] == {
        "added_in_after": ["new-zone"],
        "removed_from_after": [],
    }
    assert resilience["failure_domain_regressions"] == []


def test_diff_does_not_compare_failure_domain_present_only_in_before_architecture():
    before = _architecture(
        failure_domains=[{"id": "retired-zone", "kind": "zone"}],
        provider_domains=["retired-zone"],
    )
    after = _architecture()

    result = diff_architectures(before, after)

    resilience = result["resilience"]
    assert resilience["compared_failure_domains"] == 0
    assert resilience["uncompared_failure_domains"] == {
        "added_in_after": [],
        "removed_from_after": ["retired-zone"],
    }
    assert resilience["failure_domain_regressions"] == []


def test_parent_domain_impact_lists_components_in_descendant_domains():
    architecture = _architecture(
        failure_domains=[
            {"id": "region-a", "kind": "region"},
            {"id": "zone-a", "kind": "zone", "parent_id": "region-a"},
        ],
        provider_domains=["zone-a"],
    )

    result = analyze_architecture(architecture)

    region_impact = next(
        item for item in result["failure_domain_impacts"]
        if item["failure_domain"] == "region-a"
    )
    assert region_impact["critical_capabilities_unavailable"] == ["purchase-capability"]

    finding = next(
        item for item in result["findings"]
        if item["id"] == "domain-impact-region-a"
    )
    assert set(finding["affected_components"]) == {
        "payment-provider",
        "purchase-capability",
    }



def test_frontend_package_version_matches_python_distribution_version():
    root = Path(__file__).resolve().parents[1]
    package = json.loads((root / "web/package.json").read_text(encoding="utf-8"))
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(a|b|rc)(\d+)", __version__)
    if match:
        stage = {"a": "alpha", "b": "beta", "rc": "rc"}[match.group(2)]
        expected = f"{match.group(1)}-{stage}.{match.group(3)}"
    else:
        expected = __version__
    assert package["version"] == expected
    lock = json.loads((root / "web/package-lock.json").read_text(encoding="utf-8"))
    assert lock["version"] == expected
    assert lock["packages"][""]["version"] == expected


def test_authoritative_1_0_checklist_is_included_in_source_distribution():
    root = Path(__file__).resolve().parents[1]
    checklist = root / "RELEASE_CHECKLIST_1.0.0.md"
    manifest = (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines()
    verifier = (root / "scripts/verify_distributions.py").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    roadmap = (root / "ROADMAP.md").read_text(encoding="utf-8")

    assert checklist.is_file()
    assert "include RELEASE_CHECKLIST_1.0.0.md" in manifest
    assert '"RELEASE_CHECKLIST_1.0.0.md"' in verifier
    assert "RELEASE_CHECKLIST_1.0.0.md" in readme
    assert "RELEASE_CHECKLIST_1.0.0.md" in roadmap


def test_release_workflow_requires_main_ancestry_and_checks_web_archive():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/release.yml").read_text(encoding="utf-8")

    assert "fetch-depth: 0" in workflow
    assert "git merge-base --is-ancestor" in workflow
    assert "tar -tzf" in workflow
    assert "sha256sum" in workflow


def test_python_build_backend_is_pinned_for_reproducible_distributions():
    root = Path(__file__).resolve().parents[1]
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))

    assert pyproject["build-system"]["requires"] == ["setuptools==84.2.1"]


def test_makefile_uses_the_same_coverage_gate_and_locked_frontend_install():
    root = Path(__file__).resolve().parents[1]
    makefile = (root / "Makefile").read_text(encoding="utf-8")

    assert "--cov-fail-under=85" in makefile
    assert "--cov-fail-under=75" not in makefile
    assert "cd web && npm ci" in makefile
    assert "cd web && npm install" not in makefile


def test_source_distribution_excludes_superseded_alpha_release_documents():
    root = Path(__file__).resolve().parents[1]
    manifest = (root / "MANIFEST.in").read_text(encoding="utf-8").splitlines()

    assert "include RELEASE_CHECKLIST_1.0.0.md" in manifest
    assert "include RELEASE_CHECKLIST_0.3.0a1.md" not in manifest
    assert "include RELEASE_CHECKLIST_0.3.0a3.md" not in manifest
    assert "include RELEASE_AUDIT_0.3.0a1.md" not in manifest


def test_readme_relative_markdown_links_resolve_to_repository_files():
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    targets = re.findall(r"\]\(([^)]+)\)", readme)

    for target in targets:
        target = target.split("#", 1)[0].strip()
        if not target or target.startswith(("https://", "http://", "mailto:")):
            continue
        assert (root / target).is_file(), f"README link does not resolve: {target}"


def test_release_workflow_is_valid_yaml_with_build_and_publish_jobs():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github/workflows/release.yml").read_text(encoding="utf-8")
    )

    assert set(workflow["jobs"]) == {"build", "publish"}


def test_all_external_github_actions_are_pinned_to_full_commit_shas():
    root = Path(__file__).resolve().parents[1]
    workflow_paths = [
        root / ".github/workflows/ci.yml",
        root / ".github/workflows/release.yml",
        root / ".github/actions/resilience-check/action.yml",
        root / "examples/github-actions/resilience.yml",
        root / "examples/ci/impactgraph-resilience.yml",
    ]
    for workflow_path in workflow_paths:
        content = workflow_path.read_text(encoding="utf-8")
        workflow = yaml.safe_load(content)
        assert "jobs" in workflow or "runs" in workflow
        references = []
        for line in content.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[0] == "uses:":
                references.append(parts[1])
            elif len(parts) >= 3 and parts[0] == "-" and parts[1] == "uses:":
                references.append(parts[2])
        assert references, f"No action references found in {workflow_path.name}"
        for reference in references:
            if reference.startswith("./"):
                continue
            assert "@" in reference, f"Action is not versioned: {reference}"
            _repository, revision = reference.split("@", 1)
            assert re.fullmatch(r"[0-9a-f]{40}", revision), (
                f"Action must be pinned to an immutable 40-character commit SHA: {reference}"
            )


def test_ci_verifies_wheel_and_sdist_on_a_separate_clean_runner():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    jobs = workflow["jobs"]
    install_job = jobs["distribution-install"]

    assert install_job["needs"] == ["python", "frontend"]
    assert install_job["runs-on"] == "ubuntu-latest"
    install_steps = "\n".join(step.get("run", "") for step in install_job["steps"])
    download_refs = [step.get("uses", "") for step in install_job["steps"]]
    assert any(reference.startswith("actions/download-artifact@") for reference in download_refs)
    assert ".clean-wheel-venv" in install_steps
    assert ".clean-sdist-venv" in install_steps
    assert "impactgraph validate" in install_steps

    python_steps = jobs["python"]["steps"]
    upload_steps = [
        step for step in python_steps
        if step.get("name") == "Upload distributions for clean-runner installation"
    ]
    assert len(upload_steps) == 1
    assert upload_steps[0]["if"] == "matrix.os == 'ubuntu-latest' && matrix.python-version == '3.12'"

