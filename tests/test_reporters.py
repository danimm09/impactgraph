from pathlib import Path

from impactgraph_resilience.analysis import analyze_architecture
from impactgraph_resilience.diff import diff_architectures
from impactgraph_resilience.loader import load_architecture, load_scenario
from impactgraph_resilience.models import Architecture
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



def test_diff_markdown_discloses_uncompared_one_sided_failure_domains():
    def architecture(domain_id: str | None) -> Architecture:
        domains = [{"id": domain_id, "kind": "zone"}] if domain_id else []
        provider = {"id": "payment-provider", "kind": "external"}
        if domain_id:
            provider["failure_domain"] = domain_id
        return Architecture.model_validate({
            "version": 1,
            "failure_domains": domains,
            "components": [
                provider,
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

    result = diff_architectures(architecture(None), architecture("new-zone"))
    resilience = result["resilience"]
    assert resilience["compared_failure_domains"] == 0
    assert resilience["uncompared_failure_domains"] == {
        "added_in_after": ["new-zone"],
        "removed_from_after": [],
    }

    rendered = diff_markdown(result)
    assert "Failure-domain comparison scope" in rendered
    assert "Shared failure domains compared: **0**" in rendered
    assert "Added domains not compared: `new-zone`" in rendered
    assert "Removed domains not compared: None" in rendered


def test_markdown_reports_escape_untrusted_html_and_heading_injection():
    simulation = {
        "scenario": {
            "id": "safe-id",
            "name": '<img src=x onerror="alert(1)">\n### injected heading',
        },
        "summary": {
            "component_count": 1,
            "affected_count": 1,
            "degraded_count": 0,
            "unavailable_count": 1,
        },
        "states": {"api": "UNAVAILABLE"},
        "trace": [{
            "iteration": 1,
            "component": "api",
            "previous_state": "HEALTHY",
            "new_state": "UNAVAILABLE",
            "explanation": '</li>\n<script>alert(2)</script>',
        }],
    }
    simulation_report = simulation_markdown(simulation)

    assert "<img" not in simulation_report
    assert "<script>" not in simulation_report
    assert "&lt;img" in simulation_report
    assert "&lt;script&gt;" in simulation_report
    assert "\n### injected heading" not in simulation_report

    analysis_report = analysis_markdown({
        "summary": {
            "components": 1,
            "dependency_groups": 0,
            "critical_capabilities": 1,
            "single_points_of_failure": 0,
            "findings": 1,
        },
        "findings": [{
            "severity": "warning",
            "title": '<svg onload="alert(3)">\n## forged section',
            "description": '<iframe src="javascript:alert(4)"></iframe>',
            "affected_components": ["api"],
            "recommendation": '<script>alert(5)</script>',
        }],
        "assumptions": ["</ul>\n## forged assumption"],
    })

    assert "<svg" not in analysis_report
    assert "<iframe" not in analysis_report
    assert "<script>" not in analysis_report
    assert "&lt;svg" in analysis_report
    assert "&lt;iframe" in analysis_report
    assert "&lt;script&gt;" in analysis_report
    assert "&lt;/ul&gt;" in analysis_report
    assert "\n## forged section" not in analysis_report
    assert "\n## forged assumption" not in analysis_report


def test_diff_markdown_escapes_simulation_errors_and_assumptions():
    architecture = load_architecture(ROOT / "examples/ecommerce/impactgraph.yaml")
    result = diff_architectures(architecture, architecture)
    result["resilience"]["simulation_comparison_supported"] = False
    result["resilience"]["simulation_error"] = '</ul>\n# forged heading <script>alert(7)</script>'
    result["assumptions"] = ['<img src=x onerror="alert(8)">\n## forged assumption']

    rendered = diff_markdown(result)

    assert "<script>" not in rendered
    assert "<img" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "&lt;img" in rendered
    assert "&lt;/ul&gt;" in rendered
    assert "\n# forged heading" not in rendered
    assert "\n## forged assumption" not in rendered

def test_diff_markdown_displays_baseline_critical_capability_changes():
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

    rendered = diff_markdown(diff_architectures(before, after))

    assert "Baseline critical-capability regressions" in rendered
    assert "`checkout`: HEALTHY → **UNAVAILABLE**" in rendered
    assert "Baseline resilience regressions: **1**" in rendered

