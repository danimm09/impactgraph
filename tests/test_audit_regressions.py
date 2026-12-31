from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from impactgraph_resilience.analysis import analyze_architecture
from impactgraph_resilience.cli import app
from impactgraph_resilience.diff import diff_architectures
from impactgraph_resilience.importers import import_docker_compose
from impactgraph_resilience.loader import ModelLoadError, load_architecture
from impactgraph_resilience.models import Architecture, PolicyFile, Scenario
from impactgraph_resilience.simulation import SimulationEngine, SimulationError

ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def _fail_open_graph(rename: bool = False, reverse: bool = False) -> tuple[Architecture, Scenario]:
    # consumer relies on x-mid with fail_open. x-mid is degraded by p, then
    # unavailable because z-mid loses r. The final fail_open result must be
    # HEALTHY independent of iteration order and identifier names.
    ids = {
        "consumer": "z-consumer" if rename else "a-consumer",
        "x": "x-mid",
        "p": "p-provider",
        "z": "z-mid",
        "r": "r-provider",
    }
    components = [{"id": ids[key], **({"initial_state": "DEGRADED"} if key == "p" else {})}
                  for key in ids]
    if reverse:
        components.reverse()
    model = Architecture.model_validate({
        "version": 1,
        "components": components,
        "dependency_groups": [
            {"id": "x-needs-p", "consumer": ids["x"], "providers": [ids["p"]], "mode": "all"},
            {"id": "z-needs-r", "consumer": ids["z"], "providers": [ids["r"]], "mode": "all"},
            {"id": "x-needs-z", "consumer": ids["x"], "providers": [ids["z"]], "mode": "all"},
            {"id": "consumer-fail-open", "consumer": ids["consumer"], "providers": [ids["x"]],
             "mode": "all", "on_below_threshold": "fail_open"},
        ],
    })
    scenario = Scenario.model_validate({
        "version": 1, "scenario": {"id": "order-test"},
        "faults": [{"target": ids["r"], "state": "UNAVAILABLE"}],
    })
    return model, scenario


def test_fail_open_is_evaluated_from_final_provider_state_not_intermediate_state():
    architecture, scenario = _fail_open_graph()
    result = SimulationEngine(architecture).run(scenario)
    assert result.states["x-mid"] == "UNAVAILABLE"
    assert result.states["a-consumer"] == "HEALTHY"


def test_fail_open_result_is_independent_of_component_names_and_declaration_order():
    first_architecture, first_scenario = _fail_open_graph()
    renamed_architecture, renamed_scenario = _fail_open_graph(rename=True, reverse=True)
    first = SimulationEngine(first_architecture).run(first_scenario)
    renamed = SimulationEngine(renamed_architecture).run(renamed_scenario)
    assert first.states["a-consumer"] == renamed.states["z-consumer"] == "HEALTHY"


def test_cyclic_architecture_is_rejected_with_explanation():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "a"}, {"id": "b"}],
        "dependency_groups": [
            {"id": "a-b", "consumer": "a", "providers": ["b"]},
            {"id": "b-a", "consumer": "b", "providers": ["a"]},
        ],
    })
    with pytest.raises(SimulationError, match="cyclic dependency graph"):
        SimulationEngine(architecture)


def test_failure_domain_analysis_detects_quorum_loss_when_only_two_of_three_share_domain():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "a", "failure_domains": ["cloud-x", "region-a", "zone-a"]},
            {"id": "b", "failure_domains": ["cloud-x", "region-a", "zone-a"]},
            {"id": "c", "failure_domains": ["cloud-x", "region-a", "zone-b"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "purchase-quorum", "consumer": "purchase", "providers": ["a", "b", "c"],
            "mode": "quorum", "min_available": 2,
        }],
    })
    analysis = analyze_architecture(architecture)
    assert any(
        item["failure_domain"] == "zone-a" and "purchase" in item["critical_capabilities_unavailable"]
        for item in analysis["failure_domain_impacts"]
    )


def test_unknown_failure_domain_placement_is_reported_for_redundant_group():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "a", "failure_domain": "zone-a"},
            {"id": "b"},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "g", "consumer": "cap", "providers": ["a", "b"], "mode": "any"}],
    })
    analysis = analyze_architecture(architecture)
    assert any(item["id"] == "unknown-domain-g" for item in analysis["findings"])


def test_yaml_duplicate_keys_are_rejected(tmp_path: Path):
    path = tmp_path / "duplicate.yaml"
    path.write_text("version: 1\ncomponents:\n  - id: api\n    kind: service\n    kind: database\n", encoding="utf-8")
    with pytest.raises(ModelLoadError, match="duplicate key"):
        load_architecture(path)


def test_yaml_recursive_alias_is_rejected(tmp_path: Path):
    path = tmp_path / "recursive.yaml"
    path.write_text("x: &x [*x]\n", encoding="utf-8")
    with pytest.raises(ModelLoadError, match="Recursive YAML aliases"):
        load_architecture(path)


def test_cli_simulate_json_is_valid_unwrapped_json():
    result = runner.invoke(app, [
        "simulate", "--model", str(ROOT / "examples/ecommerce/impactgraph.yaml"),
        "--scenario", str(ROOT / "examples/ecommerce/scenarios/payment-provider-outage.yaml"),
        "--format", "json",
    ], terminal_width=40)
    assert result.exit_code == 0, result.stdout
    parsed = json.loads(result.stdout)
    assert parsed["states"]["purchase-capability"] == "DEGRADED"


def test_cli_check_json_is_valid_unwrapped_json():
    result = runner.invoke(app, [
        "check", "--model", str(ROOT / "examples/ecommerce/impactgraph.yaml"),
        "--policies", str(ROOT / "examples/ecommerce/policies/resilience.yaml"),
        "--scenarios", str(ROOT / "examples/ecommerce/scenarios"),
    ], terminal_width=40)
    assert result.exit_code == 0, result.stdout
    parsed = json.loads(result.stdout)
    assert parsed["summary"]["status"] == "PASS"


def test_architecture_diff_reports_topology_and_resilience_regressions():
    before = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider-a"}, {"id": "provider-b"},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "redundancy", "consumer": "cap", "providers": ["provider-a", "provider-b"], "mode": "any"}],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider-a"}, {"id": "provider-b"},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "single-provider", "consumer": "cap", "providers": ["provider-a"], "mode": "all"}],
    })
    result = diff_architectures(before, after)
    assert result["summary"]["resilience_regressions"] == 1
    assert result["resilience"]["regressions"][0]["capability"] == "cap"


def test_contracts_support_aggregate_assertions():
    from impactgraph_resilience.contracts import evaluate_contracts

    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "cache"}, {"id": "login", "kind": "capability", "criticality": "critical"}],
        "dependency_groups": [{"id": "login-cache", "consumer": "login", "providers": ["cache"], "mode": "optional", "on_below_threshold": "fail_open"}],
    })
    policy = PolicyFile.model_validate({
        "version": 1,
        "policies": [{
            "id": "login-survives", "scenarios": ["cache-down"],
            "must_remain_healthy": ["login"], "maximum_affected_components": 1,
            "maximum_unavailable_components": 1,
        }],
    })
    scenario = Scenario.model_validate({
        "version": 1, "scenario": {"id": "cache-down"},
        "faults": [{"target": "cache", "state": "UNAVAILABLE"}],
    })
    result = evaluate_contracts(architecture, policy, {"cache-down": scenario})
    assert result["summary"]["status"] == "PASS"


def test_diff_cli_emits_json():
    before = ROOT / "examples/ecommerce/impactgraph.yaml"
    result = runner.invoke(app, [
        "diff", "--before", str(before), "--after", str(before), "--format", "json",
    ], terminal_width=40)
    assert result.exit_code == 0, result.stdout
    parsed = json.loads(result.stdout)
    assert parsed["summary"]["resilience_regressions"] == 0


def test_bundled_example_command_copies_all_resources(tmp_path: Path):
    destination = tmp_path / "example"
    result = runner.invoke(app, ["example", "--output", str(destination)])
    assert result.exit_code == 0, result.stdout
    assert (destination / "impactgraph.yaml").is_file()
    assert (destination / "scenarios" / "payment-provider-outage.yaml").is_file()
    assert (destination / "policies" / "resilience.yaml").is_file()
    assert (destination / "schemas" / "architecture.schema.json").is_file()
    load_architecture(destination / "impactgraph.yaml")


def test_analysis_does_not_claim_cycle_simulation_is_supported():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "a"}, {"id": "b"}, {"id": "critical", "kind": "capability", "criticality": "critical"}],
        "dependency_groups": [
            {"id": "a-b", "consumer": "a", "providers": ["b"]},
            {"id": "b-a", "consumer": "b", "providers": ["a"]},
        ],
    })
    report = analyze_architecture(architecture)
    assert report["simulation_supported"] is False
    assert report["summary"]["single_points_of_failure"] == 0
    assert report["cycles"] == [["a", "b"]]


def test_diff_does_not_infer_new_single_points_from_unsupported_cycle():
    cyclic = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "a"}, {"id": "b"}, {"id": "cap", "kind": "capability", "criticality": "critical"}],
        "dependency_groups": [
            {"id": "a-b", "consumer": "a", "providers": ["b"]},
            {"id": "b-a", "consumer": "b", "providers": ["a"]},
        ],
    })
    result = diff_architectures(cyclic, cyclic)
    assert result["resilience"]["simulation_comparison_supported"] is False
    assert result["resilience"]["single_point_comparison_supported"] is False
    assert result["resilience"]["new_single_points_of_failure"] == []


def test_cli_diff_can_fail_on_resilience_regression(tmp_path: Path) -> None:
    before = {
        "version": 1,
        "components": [
            {"id": "provider-a"}, {"id": "provider-b"},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "redundancy", "consumer": "cap", "providers": ["provider-a", "provider-b"], "mode": "any"}],
    }
    after = {
        "version": 1,
        "components": [
            {"id": "provider-a"}, {"id": "provider-b"},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "single-provider", "consumer": "cap", "providers": ["provider-a"], "mode": "all"}],
    }
    before_path = tmp_path / "before.yaml"
    after_path = tmp_path / "after.yaml"
    before_path.write_text(yaml.safe_dump(before), encoding="utf-8")
    after_path.write_text(yaml.safe_dump(after), encoding="utf-8")
    result = runner.invoke(app, [
        "diff", "--before", str(before_path), "--after", str(after_path),
        "--format", "json", "--fail-on-regression",
    ])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["summary"]["resilience_regressions"] > 0


def test_failure_domains_are_trimmed_and_normalized():
    component = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "api", "failure_domains": [" region:a ", "zone:a"]}],
    }).components[0]
    assert component.all_failure_domains == ("region:a", "zone:a")
    with pytest.raises(ValueError, match="after whitespace normalization"):
        Architecture.model_validate({
            "version": 1,
            "components": [{"id": "api", "failure_domains": ["zone:a", " zone:a "]}],
        })


def test_analysis_skips_components_outside_critical_capability_closure():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "critical-db"},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
            {"id": "orphan-worker"},
        ],
        "dependency_groups": [{
            "id": "purchase-db", "consumer": "purchase", "providers": ["critical-db"],
        }],
    })
    report = analyze_architecture(architecture, include_single_failure_outcomes=True)
    assert report["summary"]["single_component_faults_analyzed"] == 1
    assert "orphan-worker" not in report["single_failure_outcomes"]
    assert "critical-db" in report["single_failure_outcomes"]


def test_api_can_serve_cyclic_model_for_inspection(tmp_path: Path):
    from tests_helpers.asgi_client import SyncASGITestClient as TestClient

    from impactgraph_resilience.api import create_app

    model_path = tmp_path / "cyclic.yaml"
    model_path.write_text(yaml.safe_dump({
        "version": 1,
        "components": [{"id": "a"}, {"id": "b"}, {"id": "cap", "kind": "capability", "criticality": "critical"}],
        "dependency_groups": [
            {"id": "a-b", "consumer": "a", "providers": ["b"]},
            {"id": "b-a", "consumer": "b", "providers": ["a"]},
        ],
    }), encoding="utf-8")
    client = TestClient(create_app(model_path))
    assert client.get("/api/v1/architecture").status_code == 200
    analysis = client.get("/api/v1/analysis")
    assert analysis.status_code == 200
    assert analysis.json()["simulation_supported"] is False


def test_docker_compose_importer_marks_startup_edges_as_unconfirmed(tmp_path: Path):
    from impactgraph_resilience.importers import import_docker_compose

    compose = tmp_path / "compose.yaml"
    compose.write_text("""
name: shop
services:
  api:
    image: api:latest
    depends_on:
      db:
        condition: service_healthy
  db:
    image: postgres:16
""", encoding="utf-8")
    architecture = import_docker_compose(compose)
    assert {component.id for component in architecture.components} == {"api", "db"}
    group = architecture.dependency_groups[0]
    assert group.provenance == "imported"
    assert group.mode == "optional"
    assert group.on_below_threshold == "fail_open"
    assert "does not prove a runtime functional dependency" in group.evidence
    report = analyze_architecture(architecture)
    assert any(item["id"] == f"unconfirmed-provenance-{group.id}" for item in report["findings"])


def test_docker_compose_importer_rejects_unknown_dependency(tmp_path: Path):
    from impactgraph_resilience.importers import import_docker_compose
    from impactgraph_resilience.loader import ModelLoadError

    compose = tmp_path / "compose.yaml"
    compose.write_text("services:\n  api:\n    depends_on: [missing]\n", encoding="utf-8")
    with pytest.raises(ModelLoadError, match="unknown service"):
        import_docker_compose(compose)


def test_cli_import_compose_writes_valid_architecture(tmp_path: Path):
    source = ROOT / "examples/docker-compose/compose.yaml"
    output = tmp_path / "imported.yaml"
    result = runner.invoke(app, ["import-compose", str(source), "--output", str(output)])
    assert result.exit_code == 0, result.stdout
    imported = load_architecture(output)
    assert len(imported.components) == 3
    assert len(imported.dependency_groups) == 2


def test_architecture_diff_detects_failure_domain_resilience_regressions():
    before = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider-a", "failure_domains": ["zone-a"]},
            {"id": "provider-b", "failure_domains": ["zone-b"]},
            {"id": "provider-c", "failure_domains": ["zone-c"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "payments", "consumer": "purchase",
            "providers": ["provider-a", "provider-b", "provider-c"],
            "mode": "quorum", "min_available": 2,
        }],
    })
    after = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider-a", "failure_domains": ["zone-a"]},
            {"id": "provider-b", "failure_domains": ["zone-a"]},
            {"id": "provider-c", "failure_domains": ["zone-c"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "payments", "consumer": "purchase",
            "providers": ["provider-a", "provider-b", "provider-c"],
            "mode": "quorum", "min_available": 2,
        }],
    })
    result = diff_architectures(before, after)
    assert result["summary"]["failure_domain_regressions"] == 1
    assert result["resilience"]["failure_domain_regressions"][0]["failure_domain"] == "zone-a"
    assert result["resilience"]["failure_domain_regressions"][0]["before_state"] == "DEGRADED"
    assert result["resilience"]["failure_domain_regressions"][0]["after_state"] == "UNAVAILABLE"


def test_dependency_provider_order_is_normalized_for_semantic_diff():
    first = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "a"}, {"id": "b"}, {"id": "cap", "kind": "capability"}],
        "dependency_groups": [{"id": "g", "consumer": "cap", "providers": ["b", "a"], "mode": "all"}],
    })
    second = Architecture.model_validate({
        "version": 1,
        "components": [{"id": "a"}, {"id": "b"}, {"id": "cap", "kind": "capability"}],
        "dependency_groups": [{"id": "g", "consumer": "cap", "providers": ["a", "b"], "mode": "all"}],
    })
    result = diff_architectures(first, second)
    assert result["summary"]["changed_dependency_groups"] == 0


def test_cli_diff_fail_on_regression_includes_failure_domains(tmp_path: Path):
    before = {
        "version": 1,
        "components": [
            {"id": "provider-a", "failure_domains": ["zone-a"]},
            {"id": "provider-b", "failure_domains": ["zone-b"]},
            {"id": "provider-c", "failure_domains": ["zone-c"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "payments", "consumer": "purchase",
            "providers": ["provider-a", "provider-b", "provider-c"],
            "mode": "quorum", "min_available": 2,
        }],
    }
    after = {
        "version": 1,
        "components": [
            {"id": "provider-a", "failure_domains": ["zone-a"]},
            {"id": "provider-b", "failure_domains": ["zone-a"]},
            {"id": "provider-c", "failure_domains": ["zone-c"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "payments", "consumer": "purchase",
            "providers": ["provider-a", "provider-b", "provider-c"],
            "mode": "quorum", "min_available": 2,
        }],
    }
    before_path = tmp_path / "before-domain.yaml"
    after_path = tmp_path / "after-domain.yaml"
    before_path.write_text(yaml.safe_dump(before), encoding="utf-8")
    after_path.write_text(yaml.safe_dump(after), encoding="utf-8")
    result = runner.invoke(app, [
        "diff", "--before", str(before_path), "--after", str(after_path),
        "--format", "json", "--fail-on-regression",
    ])
    assert result.exit_code == 1
    parsed = json.loads(result.stdout)
    assert parsed["summary"]["failure_domain_regressions"] == 1


def test_analysis_handles_unicode_and_long_failure_domain_labels():
    domain = "region eu-west / 東京"
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider-a", "failure_domains": [domain]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "purchase-provider", "consumer": "purchase", "providers": ["provider-a"]}],
    })
    report = analyze_architecture(architecture)
    assert report["summary"]["failure_domains_analyzed"] == 1
    assert report["failure_domain_impacts"][0]["failure_domain"] == domain


def test_compose_importer_bounds_long_service_ids_without_collisions(tmp_path: Path):
    first_name = "service-" + "a" * 120 + "-one"
    second_name = "service-" + "a" * 120 + "-two"
    compose_path = tmp_path / "compose.yaml"
    compose_path.write_text(yaml.safe_dump({
        "services": {first_name: {"image": "example:a"}, second_name: {"image": "example:b"}},
    }), encoding="utf-8")
    imported = import_docker_compose(compose_path)
    ids = [component.id for component in imported.components]
    assert len(set(ids)) == 2
    assert all(len(item) <= 128 for item in ids)


def test_analysis_does_not_report_zero_findings_when_scenario_budget_is_exceeded():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider", "failure_domains": ["zone-a"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "purchase-provider", "consumer": "purchase", "providers": ["provider"]}],
    })
    report = analyze_architecture(architecture, max_scenarios=1)
    assert report["simulation_supported"] is True
    assert report["analysis_complete"] is False
    assert report["analysis_limit"]["exceeded"] is True
    assert report["summary"]["single_component_faults_analyzed"] == 0
    assert any(item["id"] == "analysis-scenario-limit" for item in report["findings"])


def test_diff_reports_incomplete_when_scenario_budget_is_exceeded():
    architecture = Architecture.model_validate({
        "version": 1,
        "components": [
            {"id": "provider", "failure_domains": ["zone-a"]},
            {"id": "purchase", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{"id": "purchase-provider", "consumer": "purchase", "providers": ["provider"]}],
    })
    result = diff_architectures(architecture, architecture, max_scenarios=1)
    assert result["resilience"]["simulation_comparison_supported"] is False
    assert "scenario limit" in result["resilience"]["simulation_error"]


def test_diff_cli_fails_closed_when_scenario_budget_is_exceeded():
    before = ROOT / "examples/ecommerce/impactgraph.yaml"
    result = runner.invoke(app, [
        "diff", "--before", str(before), "--after", str(before),
        "--max-scenarios", "1", "--format", "json", "--fail-on-regression",
    ], terminal_width=40)
    assert result.exit_code == 2, result.stdout
    parsed = json.loads(result.stdout)
    assert parsed["resilience"]["simulation_comparison_supported"] is False
    assert parsed["resilience"]["analysis_limits"]["before"]["exceeded"] is True


def test_parent_failure_domain_outage_reaches_nested_zone_members():
    architecture = Architecture.model_validate({
        "version": 1,
        "failure_domains": [
            {"id": "cloud-a", "kind": "provider"},
            {"id": "region-a", "kind": "region", "parent_id": "cloud-a"},
            {"id": "zone-a", "kind": "zone", "parent_id": "region-a"},
        ],
        "components": [
            {"id": "db", "failure_domains": ["zone-a"]},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "cap-needs-db", "consumer": "cap", "providers": ["db"],
            "mode": "all", "on_below_threshold": "fail_closed",
        }],
    })
    scenario = Scenario.model_validate({
        "version": 1,
        "scenario": {"id": "region-down"},
        "faults": [{"target": "region-a", "target_type": "failure_domain", "state": "UNAVAILABLE"}],
    })
    result = SimulationEngine(architecture).run(scenario)
    assert result.states["db"] == "UNAVAILABLE"
    assert result.states["cap"] == "UNAVAILABLE"


def test_failure_domain_hierarchy_rejects_cycles_and_unknown_memberships():
    with pytest.raises(ValueError, match="cycle"):
        Architecture.model_validate({
            "version": 1,
            "failure_domains": [
                {"id": "region-a", "parent_id": "zone-a"},
                {"id": "zone-a", "parent_id": "region-a"},
            ],
            "components": [{"id": "svc"}],
        })
    with pytest.raises(ValueError, match="undeclared failure domains"):
        Architecture.model_validate({
            "version": 1,
            "failure_domains": [{"id": "zone-a", "kind": "zone"}],
            "components": [{"id": "svc", "failure_domain": "zone-unknown"}],
        })


def test_shared_parent_domain_is_found_when_providers_use_different_child_zones():
    architecture = Architecture.model_validate({
        "version": 1,
        "failure_domains": [
            {"id": "cloud-a", "kind": "provider"},
            {"id": "region-a", "kind": "region", "parent_id": "cloud-a"},
            {"id": "zone-a", "kind": "zone", "parent_id": "region-a"},
            {"id": "zone-b", "kind": "zone", "parent_id": "region-a"},
        ],
        "components": [
            {"id": "provider-a", "failure_domains": ["zone-a"]},
            {"id": "provider-b", "failure_domains": ["zone-b"]},
            {"id": "provider-c", "failure_domain": "cloud-a"},
            {"id": "cap", "kind": "capability", "criticality": "critical"},
        ],
        "dependency_groups": [{
            "id": "quorum", "consumer": "cap", "providers": ["provider-a", "provider-b", "provider-c"],
            "mode": "quorum", "min_available": 2, "on_below_threshold": "fail_closed",
        }],
    })
    analysis = analyze_architecture(architecture)
    assert any("region-a" in finding["id"] for finding in analysis["findings"])
    assert any(item["failure_domain"] == "region-a" for item in analysis["failure_domain_impacts"])


def test_architecture_diff_reports_failure_domain_parent_changes():
    base = Architecture.model_validate({
        "version": 1,
        "failure_domains": [
            {"id": "region-a", "kind": "region"},
            {"id": "region-b", "kind": "region"},
            {"id": "zone-a", "kind": "zone", "parent_id": "region-a"},
        ],
        "components": [{"id": "service", "failure_domain": "zone-a"}],
    })
    proposed = Architecture.model_validate({
        "version": 1,
        "failure_domains": [
            {"id": "region-a", "kind": "region"},
            {"id": "region-b", "kind": "region"},
            {"id": "zone-a", "kind": "zone", "parent_id": "region-b"},
        ],
        "components": [{"id": "service", "failure_domain": "zone-a"}],
    })
    result = diff_architectures(base, proposed)
    assert result["summary"]["changed_failure_domains"] == 1
    assert result["structural_changes"]["failure_domains"]["changed"][0]["id"] == "zone-a"


def test_docker_compose_importer_rejects_malformed_profiles(tmp_path: Path):
    from impactgraph_resilience.importers import import_docker_compose

    compose = tmp_path / "compose.yaml"
    compose.write_text("services:\n  api:\n    profiles: [web, 42]\n", encoding="utf-8")
    with pytest.raises(ModelLoadError, match="profiles must be a list"):
        import_docker_compose(compose)


def test_contract_cli_writes_sarif_for_failed_policy(tmp_path: Path):
    model = tmp_path / "architecture.yaml"
    policies = tmp_path / "policies.yaml"
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    model.write_text("version: 1\ncomponents:\n  - id: capability\n    kind: capability\n", encoding="utf-8")
    policies.write_text(
        "version: 1\npolicies:\n  - id: must-stay-healthy\n    scenarios: [outage]\n    must_remain_healthy: [capability]\n",
        encoding="utf-8",
    )
    (scenarios / "outage.yaml").write_text(
        "version: 1\nscenario:\n  id: outage\nfaults:\n  - target: capability\n    state: UNAVAILABLE\n",
        encoding="utf-8",
    )
    sarif_path = tmp_path / "reports" / "impactgraph.sarif"
    result = runner.invoke(app, [
        "check", "--model", str(model), "--policies", str(policies),
        "--scenarios", str(scenarios), "--sarif-output", str(sarif_path),
    ])
    assert result.exit_code == 1, result.stdout
    report = json.loads(sarif_path.read_text(encoding="utf-8"))
    assert report["version"] == "2.1.0"
    assert report["runs"][0]["results"][0]["ruleId"] == "must-stay-healthy"
    assert report["runs"][0]["results"][0]["properties"]["scenarioId"] == "outage"


def test_init_command_creates_valid_hierarchical_failure_domains(tmp_path: Path):
    model = tmp_path / "starter.yaml"
    result = runner.invoke(app, ["init", "--output", str(model)])
    assert result.exit_code == 0, result.stdout
    architecture = load_architecture(model)
    assert architecture.failure_domain_map["region-a"].kind == "region"
    assert architecture.effective_failure_domains("checkout") == ("region-a",)



def test_self_dependency_is_rejected_during_model_validation():
    import pytest
    from pydantic import ValidationError

    from impactgraph_resilience.models import Architecture

    with pytest.raises(ValidationError, match="cannot depend on itself"):
        Architecture.model_validate({
            "version": 1,
            "components": [{"id": "loop", "kind": "service"}],
            "dependency_groups": [{"id": "self", "consumer": "loop", "providers": ["loop"]}],
        })
