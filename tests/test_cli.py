from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from impactgraph_resilience import __version__
from impactgraph_resilience.cli import app
from impactgraph_resilience.loader import load_architecture

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "examples/ecommerce/impactgraph.yaml"
SCENARIOS = ROOT / "examples/ecommerce/scenarios"
POLICIES = ROOT / "examples/ecommerce/policies/resilience.yaml"
runner = CliRunner()


def _flat_console_output(output: str) -> str:
    return " ".join(output.split())


def test_version_option_reports_installed_package_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_init_refuses_overwrite_unless_force_is_given(tmp_path: Path):
    target = tmp_path / "nested" / "impactgraph.yaml"
    target.parent.mkdir()
    target.write_text("not a model", encoding="utf-8")

    refused = runner.invoke(app, ["init", "--output", str(target)])
    assert refused.exit_code == 2
    assert target.read_text(encoding="utf-8") == "not a model"

    replaced = runner.invoke(app, ["init", "--output", str(target), "--force"])
    assert replaced.exit_code == 0
    assert load_architecture(target).system.id == "example-system"


def test_example_command_refuses_overwrite_and_force_replaces(tmp_path: Path):
    destination = tmp_path / "example"
    destination.mkdir()
    (destination / "impactgraph.yaml").write_text("stale", encoding="utf-8")

    refused = runner.invoke(app, ["example", "--output", str(destination)])
    assert refused.exit_code == 2
    assert (destination / "impactgraph.yaml").read_text(encoding="utf-8") == "stale"

    copied = runner.invoke(app, ["example", "--output", str(destination), "--force"])
    assert copied.exit_code == 0
    assert load_architecture(destination / "impactgraph.yaml").system.id == "ecommerce-platform"
    assert (destination / "schemas" / "scenario.schema.json").is_file()


def test_import_compose_writes_model_and_review_report(tmp_path: Path):
    compose = tmp_path / "compose.yaml"
    compose.write_text(
        "services:\n  api:\n    image: nginx:latest\n  worker:\n    image: busybox:latest\n",
        encoding="utf-8",
    )
    model = tmp_path / "out" / "architecture.yaml"
    review = tmp_path / "reports" / "review.json"

    result = runner.invoke(app, [
        "import-compose", str(compose), "--output", str(model), "--review-output", str(review),
    ])

    assert result.exit_code == 0, result.stdout
    imported = load_architecture(model)
    assert {component.id for component in imported.components} >= {"api", "worker"}
    assert json.loads(review.read_text(encoding="utf-8"))["warnings"] is not None


def test_validate_reports_structural_model_information():
    result = runner.invoke(app, ["validate", str(MODEL)])
    assert result.exit_code == 0
    assert "structurally valid" in result.stdout
    assert "Components" in result.stdout


def test_analyze_supports_machine_readable_files_markdown_and_rejects_unknown_format(tmp_path: Path):
    output = tmp_path / "reports" / "analysis.json"
    saved = runner.invoke(app, [
        "analyze", "--model", str(MODEL), "--format", "json", "--output", str(output),
    ])
    assert saved.exit_code == 0, saved.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["summary"]["components"] > 0

    markdown = runner.invoke(app, ["analyze", "--model", str(MODEL), "--format", "markdown"])
    assert markdown.exit_code == 0
    assert "# ImpactGraph Architecture Analysis" in markdown.stdout

    unsupported = runner.invoke(app, ["analyze", "--model", str(MODEL), "--format", "xml"])
    assert unsupported.exit_code == 2
    assert "Unsupported format" in unsupported.stdout


def test_analyze_terminal_explains_when_scenario_budget_is_exceeded():
    result = runner.invoke(app, [
        "analyze", "--model", str(MODEL), "--max-scenarios", "1",
    ])
    assert result.exit_code == 0
    assert "Analysis incomplete" in result.stdout


def test_simulate_writes_markdown_and_html_reports(tmp_path: Path):
    scenario = SCENARIOS / "payment-provider-outage.yaml"
    markdown = tmp_path / "reports" / "simulation.md"
    html = tmp_path / "reports" / "simulation.html"

    markdown_result = runner.invoke(app, [
        "simulate", "--model", str(MODEL), "--scenario", str(scenario),
        "--format", "markdown", "--output", str(markdown),
    ])
    assert markdown_result.exit_code == 0, markdown_result.stdout
    assert "# Simulation:" in markdown.read_text(encoding="utf-8")

    html_result = runner.invoke(app, [
        "simulate", "--model", str(MODEL), "--scenario", str(scenario),
        "--format", "html", "--output", str(html),
    ])
    assert html_result.exit_code == 0, html_result.stdout
    assert "<!doctype html>" in html.read_text(encoding="utf-8")


def test_check_writes_json_output_and_rejects_duplicate_scenario_ids(tmp_path: Path):
    output = tmp_path / "reports" / "contracts.json"
    passed = runner.invoke(app, [
        "check", "--model", str(MODEL), "--policies", str(POLICIES),
        "--scenarios", str(SCENARIOS), "--output", str(output),
    ])
    assert passed.exit_code == 0, passed.stdout
    assert json.loads(output.read_text(encoding="utf-8"))["summary"]["status"] == "PASS"
    assert "Contracts:" in passed.stdout

    duplicates = tmp_path / "duplicates"
    duplicates.mkdir()
    scenario = (
        "version: 1\nscenario:\n  id: repeated\nfaults:\n"
        "  - target: checkout-service\n    state: UNAVAILABLE\n"
    )
    (duplicates / "one.yaml").write_text(scenario, encoding="utf-8")
    (duplicates / "two.yml").write_text(scenario, encoding="utf-8")
    rejected = runner.invoke(app, [
        "check", "--model", str(MODEL), "--policies", str(POLICIES),
        "--scenarios", str(duplicates),
    ])
    assert rejected.exit_code == 2
    assert "Duplicate scenario ID" in rejected.stdout


def test_cut_sets_exports_json_and_returns_three_for_incomplete_analysis(tmp_path: Path):
    complete = runner.invoke(app, [
        "cut-sets", "--model", str(MODEL), "--format", "json",
    ])
    assert complete.exit_code == 0, complete.stdout
    assert "cut_sets" in json.loads(complete.stdout)

    incomplete = runner.invoke(app, [
        "cut-sets", "--model", str(MODEL), "--format", "json", "--max-scenarios", "1",
    ])
    assert incomplete.exit_code == 3, incomplete.stdout
    assert json.loads(incomplete.stdout)["complete"] is False


def test_graph_exports_mermaid_file(tmp_path: Path):
    output = tmp_path / "nested" / "architecture.mmd"
    result = runner.invoke(app, ["graph", "--model", str(MODEL), "--output", str(output)])
    assert result.exit_code == 0, result.stdout
    assert output.read_text(encoding="utf-8").startswith("flowchart LR")


def test_diff_supports_markdown_and_terminal_and_rejects_unknown_format():
    markdown = runner.invoke(app, [
        "diff", "--before", str(MODEL), "--after", str(MODEL), "--format", "markdown",
    ])
    assert markdown.exit_code == 0, markdown.stdout
    assert "# ImpactGraph Architecture Diff" in markdown.stdout

    terminal = runner.invoke(app, ["diff", "--before", str(MODEL), "--after", str(MODEL)])
    assert terminal.exit_code == 0
    assert "ImpactGraph architecture diff" in terminal.stdout

    unsupported = runner.invoke(app, [
        "diff", "--before", str(MODEL), "--after", str(MODEL), "--format", "csv",
    ])
    assert unsupported.exit_code == 2


def test_serve_refuses_unprotected_remote_binding_and_short_tokens(tmp_path: Path, monkeypatch):
    blocked = runner.invoke(app, [
        "serve", "--model", str(MODEL), "--host", "0.0.0.0",
    ])
    assert blocked.exit_code == 2
    assert "Refusing non-loopback bind" in blocked.stdout

    monkeypatch.setenv("IMPACTGRAPH_API_TOKEN", "too-short")
    short_token = runner.invoke(app, [
        "serve", "--model", str(MODEL), "--host", "0.0.0.0", "--allow-remote",
    ])
    assert short_token.exit_code == 2
    assert "at least 32 characters" in short_token.stdout


def test_serve_starts_loopback_server_with_safe_defaults(monkeypatch):
    import uvicorn

    import impactgraph_resilience.api as api_module

    calls = []
    monkeypatch.setattr(api_module, "create_app", lambda model, api_token=None: "fake-app")
    monkeypatch.setattr(uvicorn, "run", lambda application, **kwargs: calls.append((application, kwargs)))

    result = runner.invoke(app, ["serve", "--model", str(MODEL), "--host", "localhost"])
    assert result.exit_code == 0, result.stdout
    assert calls[0][0] == "fake-app"
    assert calls[0][1]["host"] == "localhost"
    assert calls[0][1]["access_log"] is False


def test_compose_import_refuses_to_replace_output_without_force(tmp_path: Path):
    compose = tmp_path / "compose.yaml"
    compose.write_text("services:\n  api:\n    image: nginx\n", encoding="utf-8")
    output = tmp_path / "existing.yaml"
    output.write_text("keep", encoding="utf-8")

    result = runner.invoke(app, ["import-compose", str(compose), "--output", str(output)])
    assert result.exit_code == 2
    assert output.read_text(encoding="utf-8") == "keep"



def test_simulate_timeline_command_reports_recovery_durations(tmp_path: Path):
    scenario_path = tmp_path / "timeline.yaml"
    scenario_path.write_text(
        """
version: 1
scenario:
  id: cli-timeline
duration_ms: 2000
sample_interval_ms: 1000
events:
  - at_ms: 500
    action: inject
    target: payment-primary
  - at_ms: 1500
    action: recover
    target: payment-primary
""",
        encoding="utf-8",
    )
    output = tmp_path / "report" / "timeline.json"
    result = runner.invoke(app, [
        "simulate-timeline", "--model", str(MODEL), str(scenario_path),
        "--format", "json", "--output", str(output),
    ])
    assert result.exit_code == 0, result.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["duration_by_component_ms"]["purchase-capability"]["DEGRADED"] == 1000


def test_simulate_timeline_rejects_recover_without_inject(tmp_path: Path):
    scenario_path = tmp_path / "invalid.yaml"
    scenario_path.write_text(
        """
version: 1
scenario: {id: invalid}
duration_ms: 1000
events:
  - at_ms: 500
    action: recover
    target: payment-primary
""",
        encoding="utf-8",
    )
    result = runner.invoke(app, [
        "simulate-timeline", "--model", str(MODEL), str(scenario_path),
    ])
    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert result.exception.code == 2






def test_observe_prometheus_command_writes_snapshot_report(tmp_path: Path):
    snapshot = tmp_path / "metrics.prom"
    snapshot.write_text(
        'impactgraph_component_state{impactgraph_component_id="payment-primary"} 2 1700000000000\n',
        encoding="utf-8",
    )
    output = tmp_path / "reports" / "observations.json"
    result = runner.invoke(app, [
        "observe-prometheus",
        "--model", str(MODEL),
        str(snapshot),
        "--observed-at-ms", "1700000000000",
        "--output", str(output),
    ])
    assert result.exit_code == 0, result.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["components"]["payment-primary"]["state"] == "UNAVAILABLE"
    assert report["components_observed"] == 1


def test_observe_prometheus_command_rejects_malformed_snapshot(tmp_path: Path):
    snapshot = tmp_path / "bad.prom"
    snapshot.write_text('up{impactgraph_component_id="api"} NaN\n', encoding="utf-8")
    result = runner.invoke(app, ["observe-prometheus", "--model", str(MODEL), str(snapshot)])
    assert result.exit_code == 2
    assert "Prometheus snapshot import failed" in result.stdout



def test_simulate_observed_command_uses_saved_prometheus_observation_report(tmp_path: Path):
    scenario_path = tmp_path / "observed-scenario.yaml"
    scenario_path.write_text(
        """
version: 1
scenario:
  id: observed-cli
faults: []
""",
        encoding="utf-8",
    )
    observation_path = tmp_path / "observations.json"
    observation_path.write_text(json.dumps({
        "version": 1,
        "components": {
            "payment-primary": {
                "state": "UNAVAILABLE",
                "metric": "up",
                "value": 0,
                "timestamp_ms": 1700000000000,
                "age_ms": 0,
            },
        },
    }), encoding="utf-8")
    output = tmp_path / "out" / "result.json"
    result = runner.invoke(app, [
        "simulate-observed",
        "--model", str(MODEL),
        str(scenario_path),
        "--observations", str(observation_path),
        "--output", str(output),
    ])
    assert result.exit_code == 0, result.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["states"]["payment-primary"] == "UNAVAILABLE"
    assert any(event["policy"] == "observed_baseline" for event in report["trace"])


def test_simulate_observed_command_rejects_unknown_component_ids(tmp_path: Path):
    scenario_path = tmp_path / "scenario.yaml"
    scenario_path.write_text("scenario: {id: unknown}\nfaults: []\n", encoding="utf-8")
    observation_path = tmp_path / "observations.json"
    observation_path.write_text(json.dumps({
        "components": {"not-a-component": {"state": "UNAVAILABLE"}},
    }), encoding="utf-8")
    result = runner.invoke(app, [
        "simulate-observed", "--model", str(MODEL),
        str(scenario_path), "--observations", str(observation_path),
    ])
    assert result.exit_code == 2
    assert "Observed states reference unknown component" in _flat_console_output(result.stdout)



def test_observe_prometheus_command_rejects_duplicate_mapping_keys(tmp_path: Path):
    snapshot = tmp_path / "metrics.prom"
    snapshot.write_text('up{impactgraph_component_id="api"} 1\n', encoding="utf-8")
    mapping = tmp_path / "mapping.json"
    mapping.write_text(
        '{"component_label":"impactgraph_component_id","component_label":"service"}',
        encoding="utf-8",
    )
    result = runner.invoke(app, [
        "observe-prometheus", "--model", str(MODEL), str(snapshot),
        "--mapping", str(mapping),
    ])
    assert result.exit_code == 2
    assert "Duplicate JSON object key" in result.stdout


def test_simulate_observed_command_rejects_duplicate_report_keys(tmp_path: Path):
    scenario_path = tmp_path / "scenario.yaml"
    scenario_path.write_text(
        "scenario: {id: duplicate}\nfaults: []\n", encoding="utf-8"
    )
    observation_path = tmp_path / "observations.json"
    observation_path.write_text(
        '{"components":{},"components":{"payment-primary":{"state":"UNAVAILABLE"}}}',
        encoding="utf-8",
    )
    result = runner.invoke(app, [
        "simulate-observed", "--model", str(MODEL), str(scenario_path),
        "--observations", str(observation_path),
    ])
    assert result.exit_code == 2
    assert "Duplicate JSON object key" in result.stdout



def test_monte_carlo_command_writes_reproducible_availability_report(tmp_path: Path):
    profile = tmp_path / "reliability.json"
    profile.write_text(json.dumps({
        "horizon_hours": 1,
        "sample_interval_minutes": 5,
        "trials": 5,
        "seed": 77,
        "profiles": [{
            "component_id": "payment-primary",
            "failure_rate_per_hour": 0,
            "repair_time_hours": 1,
        }],
    }), encoding="utf-8")
    output = tmp_path / "reports" / "monte-carlo.json"
    result = runner.invoke(app, [
        "monte-carlo",
        "--model", str(MODEL),
        str(profile),
        "--output", str(output),
    ])
    assert result.exit_code == 0, result.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["seed"] == 77
    assert report["summary"]["trials"] == 5
    assert report["system_availability"] == 1.0


def test_monte_carlo_command_rejects_unknown_component_profiles(tmp_path: Path):
    profile = tmp_path / "invalid.json"
    profile.write_text(json.dumps({
        "horizon_hours": 1,
        "sample_interval_minutes": 5,
        "trials": 2,
        "profiles": [{
            "component_id": "does-not-exist",
            "failure_rate_per_hour": 1,
            "repair_time_hours": 1,
        }],
    }), encoding="utf-8")
    result = runner.invoke(app, ["monte-carlo", "--model", str(MODEL), str(profile)])
    assert result.exit_code == 2
    assert "Reliability profiles reference unknown component" in _flat_console_output(result.stdout)



def test_monte_carlo_command_rejects_duplicate_request_keys(tmp_path: Path):
    profile = tmp_path / "duplicate.json"
    profile.write_text(
        '{"horizon_hours":1,"horizon_hours":2,"sample_interval_minutes":5,"trials":2}',
        encoding="utf-8",
    )
    result = runner.invoke(app, ["monte-carlo", "--model", str(MODEL), str(profile)])
    assert result.exit_code == 2
    assert "Duplicate JSON object key" in result.stdout


def test_monte_carlo_command_rejects_requests_over_the_file_size_limit(tmp_path: Path):
    profile = tmp_path / "oversized.json"
    profile.write_text(" " * (256 * 1024 + 1), encoding="utf-8")
    result = runner.invoke(app, ["monte-carlo", "--model", str(MODEL), str(profile)])
    assert result.exit_code == 2
    assert "256 KiB safety limit" in _flat_console_output(result.stdout)



def test_monte_carlo_command_renders_markdown_summary(tmp_path: Path):
    profile = tmp_path / "reliability.json"
    profile.write_text(json.dumps({
        "horizon_hours": 1,
        "sample_interval_minutes": 5,
        "trials": 5,
        "seed": 77,
        "profiles": [{
            "component_id": "payment-primary",
            "failure_rate_per_hour": 0,
            "repair_time_hours": 1,
        }],
    }), encoding="utf-8")
    result = runner.invoke(app, [
        "monte-carlo", "--model", str(MODEL), str(profile), "--format", "markdown",
    ])
    assert result.exit_code == 0, result.stdout
    assert "# ImpactGraph Monte Carlo availability estimate" in result.stdout
    assert "Approximate 95% confidence interval" in result.stdout
    assert "Assumptions and limitations" in result.stdout
