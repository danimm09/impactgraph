from pathlib import Path

from impactgraph_resilience.analysis import analyze_architecture
from impactgraph_resilience.contracts import evaluate_contracts
from impactgraph_resilience.diff import diff_architectures
from impactgraph_resilience.loader import load_policies, load_scenario
from impactgraph_resilience.models import Architecture, PolicyFile, Scenario

ROOT = Path(__file__).resolve().parents[1]


def test_example_analysis_reports_no_false_single_point_for_payment_provider(ecommerce_architecture):
    result = analyze_architecture(ecommerce_architecture)
    assert result["summary"]["components"] == 12
    assert all(item["component"] != "payment-primary" for item in result["single_points_of_failure"])
    assert result["summary"]["single_points_of_failure"] >= 1


def test_shared_failure_domain_is_reported():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "service"},
            {"id": "provider-a", "failure_domain": "same-zone"},
            {"id": "provider-b", "failure_domain": "same-zone"},
        ],
        "dependency_groups": [{"id": "providers", "consumer": "service", "providers": ["provider-a", "provider-b"], "mode": "any"}],
    })
    result = analyze_architecture(architecture)
    assert any(item["id"] == "shared-domain-providers" for item in result["findings"])


def test_contracts_pass_for_supplied_examples(ecommerce_architecture):
    policies = load_policies(ROOT / "examples/ecommerce/policies/resilience.yaml")
    scenarios = {
        model.id: model
        for model in [
            load_scenario(ROOT / "examples/ecommerce/scenarios/payment-provider-outage.yaml"),
            load_scenario(ROOT / "examples/ecommerce/scenarios/redis-outage.yaml"),
        ]
    }
    result = evaluate_contracts(ecommerce_architecture, policies, scenarios)
    assert result["summary"] == {"total": 2, "passed": 2, "failed": 0, "status": "PASS"}


def test_contract_fails_when_target_exceeds_maximum_state():
    architecture = Architecture.model_validate({"version": 1, "components": [{"id": "critical-capability", "kind": "capability"}]})
    policies = PolicyFile.model_validate({
        "version": 1,
        "policies": [{"id": "stay-healthy", "target": "critical-capability", "scenarios": ["outage"], "maximum_state": "HEALTHY"}],
    })
    outage = Scenario.model_validate({
        "version": 1, "scenario": {"id": "outage"},
        "faults": [{"target": "critical-capability", "state": "UNAVAILABLE"}],
    })
    result = evaluate_contracts(architecture, policies, {"outage": outage})
    assert result["summary"]["status"] == "FAIL"
    assert result["results"][0]["actual_state"] == "UNAVAILABLE"


def test_preexisting_unavailable_capability_is_not_misreported_as_single_point():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "gateway", "kind": "gateway"},
            {"id": "checkout-capability", "kind": "capability", "criticality": "critical", "initial_state": "UNAVAILABLE"},
        ],
        "dependency_groups": [{"id": "capability-gateway", "consumer": "checkout-capability", "providers": ["gateway"], "mode": "all"}],
    })
    result = analyze_architecture(architecture)
    assert result["single_points_of_failure"] == []
    assert result["summary"]["baseline_unavailable_critical_capabilities"] == 1


def test_removing_a_single_point_component_is_not_reported_as_a_resilience_improvement():
    before = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "database", "kind": "database"},
            {"id": "checkout", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "checkout-database",
            "consumer": "checkout",
            "providers": ["database"],
            "mode": "all",
        }],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "checkout", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [],
    })

    result = diff_architectures(before, after)

    assert result["structural_changes"]["components"]["removed"] == ["database"]
    assert result["resilience"]["resolved_single_points_of_failure"] == []
    assert result["summary"]["resolved_single_points_of_failure"] == 0


def test_removing_a_critical_capability_does_not_resolve_its_former_single_point():
    before = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "database", "kind": "database"},
            {"id": "checkout", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "checkout-database",
            "consumer": "checkout",
            "providers": ["database"],
            "mode": "all",
        }],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "database", "kind": "database"}],
        "dependency_groups": [],
    })

    result = diff_architectures(before, after)

    assert result["structural_changes"]["components"]["removed"] == ["checkout"]
    assert result["resilience"]["compared_critical_capabilities"] == 0
    assert result["resilience"]["resolved_single_points_of_failure"] == []
    assert result["summary"]["resolved_single_points_of_failure"] == 0


def test_spof_is_resolved_when_a_common_capability_moves_to_an_independent_provider():
    before = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "primary-db", "kind": "database"},
            {"id": "backup-db", "kind": "database"},
            {"id": "checkout-web", "kind": "capability", "criticality": "critical"},
            {"id": "checkout-mobile", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [
            {
                "id": "web-primary",
                "consumer": "checkout-web",
                "providers": ["primary-db"],
                "mode": "all",
            },
            {
                "id": "mobile-primary",
                "consumer": "checkout-mobile",
                "providers": ["primary-db"],
                "mode": "all",
            },
        ],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "primary-db", "kind": "database"},
            {"id": "backup-db", "kind": "database"},
            {"id": "checkout-mobile", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "mobile-backup",
            "consumer": "checkout-mobile",
            "providers": ["backup-db"],
            "mode": "all",
        }],
    })

    result = diff_architectures(before, after)

    assert result["resilience"]["compared_critical_capabilities"] == 1
    assert result["resilience"]["resolved_single_points_of_failure"] == ["primary-db"]
    assert result["resilience"]["new_single_points_of_failure"] == ["backup-db"]


def test_adding_a_critical_capability_does_not_create_a_comparable_new_spof():
    before = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "database", "kind": "database"}],
        "dependency_groups": [],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "database", "kind": "database"},
            {"id": "checkout", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "checkout-database",
            "consumer": "checkout",
            "providers": ["database"],
            "mode": "all",
        }],
    })

    result = diff_architectures(before, after)

    assert result["structural_changes"]["components"]["added"] == ["checkout"]
    assert result["resilience"]["compared_critical_capabilities"] == 0
    assert result["resilience"]["new_single_points_of_failure"] == []
    assert result["summary"]["new_single_points_of_failure"] == 0

def test_diff_detects_baseline_regression_from_a_new_unavailable_dependency():
    before = Architecture.model_validate({
        "version": 1,
        "components": [{
            "id": "checkout",
            "kind": "capability",
            "criticality": "critical",
        }],
        "dependency_groups": [],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {
                "id": "checkout",
                "kind": "capability",
                "criticality": "critical",
            },
            {
                "id": "database",
                "kind": "database",
                "initial_state": "UNAVAILABLE",
            },
        ],
        "dependency_groups": [{
            "id": "checkout-requires-database",
            "consumer": "checkout",
            "providers": ["database"],
            "mode": "all",
        }],
    })

    result = diff_architectures(before, after)

    assert result["resilience"]["baseline_regressions"] == [{
        "capability": "checkout",
        "before_state": "HEALTHY",
        "after_state": "UNAVAILABLE",
    }]
    assert result["resilience"]["baseline_improvements"] == []
    assert result["resilience"]["regressions"] == []
    assert result["summary"]["baseline_resilience_regressions"] == 1


def test_diff_detects_baseline_improvement_when_a_broken_dependency_is_removed():
    before = Architecture.model_validate({
        "version": 1,
        "components": [
            {
                "id": "checkout",
                "kind": "capability",
                "criticality": "critical",
            },
            {
                "id": "database",
                "kind": "database",
                "initial_state": "UNAVAILABLE",
            },
        ],
        "dependency_groups": [{
            "id": "checkout-requires-database",
            "consumer": "checkout",
            "providers": ["database"],
            "mode": "all",
        }],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {
                "id": "checkout",
                "kind": "capability",
                "criticality": "critical",
            },
            {
                "id": "database",
                "kind": "database",
                "initial_state": "UNAVAILABLE",
            },
        ],
        "dependency_groups": [],
    })

    result = diff_architectures(before, after)

    assert result["resilience"]["baseline_regressions"] == []
    assert result["resilience"]["baseline_improvements"] == [{
        "capability": "checkout",
        "before_state": "UNAVAILABLE",
        "after_state": "HEALTHY",
    }]
    assert result["summary"]["baseline_resilience_improvements"] == 1

