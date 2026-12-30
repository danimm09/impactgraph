from pathlib import Path

from impactgraph_resilience.analysis import analyze_architecture
from impactgraph_resilience.diff import diff_architectures
from impactgraph_resilience.loader import load_architecture, load_scenario
from impactgraph_resilience.reporters import (
    analysis_markdown,
    diff_markdown,
    simulation_markdown,
    to_html,
    to_json,
    to_mermaid,
)
from impactgraph_resilience.simulation import SimulationEngine

ROOT = Path(__file__).resolve().parents[1]


def test_report_formats_are_generated():
    architecture = load_architecture(ROOT / "examples/ecommerce/impactgraph.yaml")
    scenario = load_scenario(ROOT / "examples/ecommerce/scenarios/payment-provider-outage.yaml")
    simulation = SimulationEngine(architecture).run(scenario).to_dict()
    assert '"scenario"' in to_json(simulation)
    assert "# Simulation:" in simulation_markdown(simulation)
    assert "<!doctype html>" in to_html(simulation)
    graph = to_mermaid(architecture.model_dump(mode="json"))
    assert "flowchart LR" in graph
    assert "checkout-service" in graph


def test_json_renderer_supports_compact_unicode_output():
    rendered = to_json({"mensaje": "resiliencia ñ"}, pretty=False)
    assert rendered == '{"mensaje": "resiliencia ñ"}'


def test_analysis_markdown_renders_findings_and_empty_findings():
    architecture = load_architecture(ROOT / "examples/ecommerce/impactgraph.yaml")
    report = analyze_architecture(architecture)
    rendered = analysis_markdown(report)
    assert "# ImpactGraph Architecture Analysis" in rendered
    assert "## Findings" in rendered
    assert "## Assumptions" in rendered

    empty = analysis_markdown({
        "summary": {
            "components": 1,
            "dependency_groups": 0,
            "critical_capabilities": 0,
            "single_points_of_failure": 0,
            "findings": 0,
        },
        "findings": [],
        "assumptions": ["No production telemetry was used."],
    })
    assert "No findings were produced" in empty
    assert "Analysis complete: **yes**" in empty


def test_diff_markdown_renders_empty_structural_changes_and_resilience():
    architecture = load_architecture(ROOT / "examples/ecommerce/impactgraph.yaml")
    result = diff_architectures(architecture, architecture)
    rendered = diff_markdown(result)
    assert "# ImpactGraph Architecture Diff" in rendered
    assert "### Added" in rendered
    assert "### Modified domains" in rendered
    assert "### Failure-domain regressions" in rendered
    assert "## Assumptions" in rendered


def test_mermaid_escapes_untrusted_component_labels():
    architecture = {
        "components": [
            {"id": "api", "name": 'API "gateway" <script>alert(1)</script>', "kind": "service"},
            {"id": "db", "name": "Database\n| hostile label", "kind": "database"},
        ],
        "dependency_groups": [
            {"id": "api-db", "consumer": "api", "providers": ["db"], "mode": "all"},
        ],
    }
    rendered = to_mermaid(architecture)
    assert "&quot;gateway&quot;" in rendered
    assert "&lt;script&gt;" in rendered
    assert "\n| hostile" not in rendered
    assert "flowchart LR" in rendered


def test_html_report_escapes_all_user_controlled_text_and_handles_empty_trace():
    untrusted = {
        "scenario": {
            "id": "<script>scenario-id</script>",
            "name": '<img src=x onerror="alert(1)">',
        },
        "summary": {
            "component_count": 1,
            "affected_count": 0,
            "degraded_count": 0,
            "unavailable_count": 0,
        },
        "states": {'<svg onload="alert(2)">': "HEALTHY"},
        "trace": [],
    }

    rendered = to_html(untrusted)

    assert "<img src=x" not in rendered
    assert "<svg onload=" not in rendered
    assert "&lt;img" in rendered
    assert "&lt;svg" in rendered
    assert "No state transitions were required." in rendered


def test_html_report_escapes_all_state_fields_and_restricts_css_classes():
    untrusted = {
        "scenario": {"id": "test", "name": "Test"},
        "summary": {
            "component_count": 1,
            "affected_count": 1,
            "degraded_count": 0,
            "unavailable_count": 1,
        },
        "states": {"service": '<svg onload="alert(4)">'},
        "trace": [{
            "component": "service",
            "previous_state": '<img src=x onerror="alert(5)">',
            "new_state": '<script>alert(6)</script>',
            "explanation": "untrusted",
        }],
    }

    rendered = to_html(untrusted)

    assert 'class="unknown">&lt;svg' in rendered
    assert "<img src=x" not in rendered
    assert "<script>" not in rendered
    assert "&lt;img" in rendered
    assert "&lt;script&gt;" in rendered
