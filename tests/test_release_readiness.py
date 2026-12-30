from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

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
