"""Command-line interface for ImpactGraph Resilience."""

from __future__ import annotations

import ipaddress
import json
import os
import sys
import time
from importlib.resources import files as resource_files
from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .analysis import analyze_architecture
from .contracts import evaluate_contracts
from .cut_sets import find_minimal_cut_sets
from .diff import diff_architectures
from .graph import find_cycles
from .importers import available_importers, inspect_docker_compose, inspect_importer
from .loader import (
    ModelLoadError,
    load_architecture,
    load_policies,
    load_scenario,
    load_temporal_scenario,
)
from .models import State
from .reporters import (
    analysis_markdown,
    diff_markdown,
    simulation_markdown,
    to_html,
    to_json,
    to_mermaid,
)
from .sarif import contracts_to_sarif
from .simulation import SimulationEngine, SimulationError
from .temporal import TemporalSimulationEngine
from .observability import (
    MAX_OBSERVATION_TIMESTAMP_MS,
    MAX_PROMETHEUS_BYTES,
    PrometheusObservationMapping,
    observe_prometheus_snapshot,
)
from .reliability import MonteCarloRequest, run_monte_carlo
from .reliability import MonteCarloRequest, run_monte_carlo

def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON object key: {key!r}")
        result[key] = value
    return result


app = typer.Typer(
    name="impactgraph",
    help="Model software architectures, simulate failures, and test resilience contracts.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)
console = Console()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", is_eager=True, help="Show the installed version."),
) -> None:
    if version:
        console.print(f"ImpactGraph Resilience {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        console.print(ctx.get_help())
        raise typer.Exit()


@app.command()
def init(
    output: Path = typer.Option(Path("impactgraph.yaml"), "--output", "-o", help="Destination model file."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing file."),
) -> None:
    """Create a starter architecture model in the current directory."""
    if output.exists() and not force:
        console.print(f"[red]Refusing to overwrite {output}. Use --force.[/red]")
        raise typer.Exit(code=2)
    output.parent.mkdir(parents=True, exist_ok=True)
    template = '''version: 1
system:
  id: example-system
  name: Example System
failure_domains:
  - id: region-a
    kind: region
  - id: provider-a
    kind: provider
  - id: provider-b
    kind: provider
components:
  - id: api
    name: API Gateway
    kind: gateway
    criticality: critical
    failure_domain: region-a
  - id: checkout
    name: Checkout Service
    kind: service
    criticality: critical
    failure_domain: region-a
  - id: payment-primary
    name: Primary Payment Provider
    kind: external
    criticality: critical
    failure_domain: provider-a
  - id: payment-backup
    name: Backup Payment Provider
    kind: external
    criticality: high
    failure_domain: provider-b
  - id: checkout-capability
    name: Complete Purchase
    kind: capability
    criticality: critical
dependency_groups:
  - id: api-checkout
    consumer: api
    providers: [checkout]
    mode: all
    on_below_threshold: fail_closed
  - id: checkout-payments
    consumer: checkout
    providers: [payment-primary, payment-backup]
    mode: any
    on_below_threshold: fail_closed
  - id: purchase-checkout
    consumer: checkout-capability
    providers: [api, checkout]
    mode: all
    on_below_threshold: fail_closed
'''
    output.write_text(template, encoding="utf-8")
    console.print(Panel(f"Created starter model at [bold]{output}[/bold]\n\nNext: [cyan]impactgraph validate {output}[/cyan]", title="ImpactGraph"))



@app.command()
def example(
    output: Path = typer.Option(Path("impactgraph-example"), "--output", "-o", help="Directory to write the bundled e-commerce example."),
    force: bool = typer.Option(False, "--force", help="Overwrite matching files in the destination."),
) -> None:
    """Copy a complete bundled architecture, scenario, policy, and schema example."""
    root = resource_files("impactgraph_resilience").joinpath("resources", "examples", "ecommerce")
    targets = [(root.joinpath("impactgraph.yaml"), output / "impactgraph.yaml")]
    for folder in ("scenarios", "policies"):
        source_folder = root.joinpath(folder)
        targets.extend((item, output / folder / item.name) for item in source_folder.iterdir() if item.is_file())
    schema_root = resource_files("impactgraph_resilience").joinpath("resources", "schemas")
    targets.extend((item, output / "schemas" / item.name) for item in schema_root.iterdir() if item.is_file())
    existing = [destination for _, destination in targets if destination.exists()]
    if existing and not force:
        console.print(f"[red]Refusing to overwrite {len(existing)} existing file(s). Use --force.[/red]")
        raise typer.Exit(code=2)
    for source, destination in targets:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())
    console.print(Panel(
        f"Copied {len(targets)} example files to [bold]{output}[/bold]\n\n"
        f"Next: [cyan]impactgraph validate {output / 'impactgraph.yaml'}[/cyan]",
        title="ImpactGraph example",
    ))


@app.command("import-compose")
def import_compose_command(
    source: Path = typer.Argument(..., exists=True, readable=True, help="Docker Compose YAML file."),
    output: Path = typer.Option(Path("impactgraph.imported.yaml"), "--output", "-o", help="Destination architecture YAML."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing destination file."),
    review_output: Path | None = typer.Option(None, "--review-output", help="Optional JSON report describing imported and intentionally unmodeled Compose constructs."),
) -> None:
    """Import Compose services and emit a human-review report for ambiguous constructs."""
    if output.exists() and not force:
        console.print(f"[red]Refusing to overwrite {output}. Use --force.[/red]")
        raise typer.Exit(code=2)
    try:
        architecture, review = inspect_docker_compose(source)
    except (ModelLoadError, ValueError) as exc:
        console.print(f"[red]Compose import failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    serialized = yaml.safe_dump(
        architecture.model_dump(mode="json", exclude_none=True),
        sort_keys=False,
        allow_unicode=True,
    )
    output.write_text(serialized, encoding="utf-8")
    imported_groups = sum(group.provenance == "imported" for group in architecture.dependency_groups)
    if review_output:
        review_output.parent.mkdir(parents=True, exist_ok=True)
        review_output.write_text(to_json(review), encoding="utf-8")
        console.print(f"Wrote Compose review report to [bold]{review_output}[/bold]")
    console.print(Panel(
        f"Imported [bold]{len(architecture.components)}[/bold] services and "
        f"[bold]{imported_groups}[/bold] startup relationships to [cyan]{output}[/cyan].\n\n"
        "Imported depends_on links remain optional/fail-open.\n"
        + "\n".join(f"• {warning}" for warning in review["warnings"]),
        title="Docker Compose import",
    ))


@app.command("import")
def import_command(
    importer: str = typer.Argument(..., help="Importer name: docker-compose, kubernetes, terraform, or a trusted plugin."),
    source: Path = typer.Argument(..., exists=True, readable=True, help="Local source file."),
    output: Path = typer.Option(Path("impactgraph.imported.yaml"), "--output", "-o", help="Destination architecture YAML."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing destination file."),
    review_output: Path | None = typer.Option(None, "--review-output", help="Optional JSON report describing imported and intentionally unmodeled constructs."),
) -> None:
    """Import a local infrastructure description using a built-in or installed plugin."""
    if output.exists() and not force:
        console.print(f"[red]Refusing to overwrite {output}. Use --force.[/red]")
        raise typer.Exit(code=2)
    try:
        architecture, review = inspect_importer(importer, source)
    except (ModelLoadError, ValueError) as exc:
        console.print(f"[red]Import failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    serialized = yaml.safe_dump(
        architecture.model_dump(mode="json", exclude_none=True),
        sort_keys=False,
        allow_unicode=True,
    )
    output.write_text(serialized, encoding="utf-8")
    if review_output:
        review_output.parent.mkdir(parents=True, exist_ok=True)
        review_output.write_text(to_json(review), encoding="utf-8")
        console.print(f"Wrote importer review report to [bold]{review_output}[/bold]")
    console.print(Panel(
        f"Imported [bold]{len(architecture.components)}[/bold] components and "
        f"[bold]{len(architecture.dependency_groups)}[/bold] dependency groups "
        f"using [cyan]{importer}[/cyan] to [cyan]{output}[/cyan].\n\n"
        + "\n".join(f"• {warning}" for warning in review.get("warnings", [])),
        title="Infrastructure import",
    ))


@app.command("importers")
def list_importers_command() -> None:
    """List built-in and installed architecture importer plugins."""
    table = Table(title="Available architecture importers")
    table.add_column("Name")
    table.add_column("Type")
    for name in available_importers():
        table.add_row(name, "Built-in" if name in {"docker-compose", "kubernetes", "terraform"} else "Installed plugin")
    console.print(table)


@app.command()
def validate(model: Path = typer.Argument(..., exists=True, readable=True, help="Architecture YAML file.")) -> None:
    """Validate an architecture model and report structural warnings."""
    try:
        architecture = load_architecture(model)
    except (ModelLoadError, ValueError) as exc:
        console.print(f"[red]Validation failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    cycles = find_cycles(architecture)
    table = Table(title="Architecture validation")
    table.add_column("Check")
    table.add_column("Result")
    table.add_row("Components", str(len(architecture.components)))
    table.add_row("Dependency groups", str(len(architecture.dependency_groups)))
    table.add_row("Dependency cycles", str(len(cycles)))
    console.print(table)
    console.print("[green]Model is structurally valid.[/green]")
    if cycles:
        console.print("[yellow]Dependency cycles are detected but cannot be simulated with the current non-monotone policy semantics.[/yellow]")


@app.command()
def analyze(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    max_scenarios: int = typer.Option(500, "--max-scenarios", min=1, max=10000, help="Maximum baseline + component/domain outage simulations."),
    format: str = typer.Option("terminal", "--format", help="terminal, json, or markdown."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional output file."),
) -> None:
    """Analyze single points of failure, redundancy, cycles, and failure domains."""
    try:
        result = analyze_architecture(load_architecture(model), max_scenarios=max_scenarios)
    except (ModelLoadError, SimulationError, ValueError) as exc:
        console.print(f"[red]Analysis failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    if format == "json":
        rendered = to_json(result)
    elif format == "markdown":
        rendered = analysis_markdown(result)
    elif format == "terminal":
        summary = result["summary"]
        table = Table(title="ImpactGraph resilience analysis")
        table.add_column("Metric")
        table.add_column("Value", justify="right")
        for key, label in [
            ("components", "Components"), ("dependency_groups", "Dependency groups"),
            ("critical_capabilities", "Critical capabilities"), ("single_points_of_failure", "Single points of failure"),
            ("findings", "Findings"),
        ]:
            table.add_row(label, str(summary[key]))
        table.add_row("Dependency cycles", str(len(result["cycles"])))
        console.print(table)
        if not result["analysis_complete"]:
            limit = result["analysis_limit"]
            console.print(
                f"[yellow]Analysis incomplete:[/yellow] {limit['estimated_scenarios']} scenarios required; "
                f"limit is {limit['max_scenarios']}. Use --max-scenarios to raise the bound."
            )
        for finding in result["findings"]:
            color = {"critical": "red", "warning": "yellow", "info": "cyan"}.get(finding["severity"], "white")
            console.print(f"[{color}]{finding['severity'].upper()}[/{color}] {finding['title']}: {finding['description']}")
        return
    else:
        console.print("[red]Unsupported format. Choose terminal, json, or markdown.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)


@app.command()
def simulate(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    scenario: Path = typer.Option(..., "--scenario", "-s", exists=True, readable=True, help="Scenario YAML file."),
    format: str = typer.Option("terminal", "--format", help="terminal, json, markdown, or html."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional output file."),
) -> None:
    """Simulate one or more injected component failures."""
    try:
        architecture = load_architecture(model)
        scenario_model = load_scenario(scenario)
        result = SimulationEngine(architecture).run(scenario_model).to_dict()
    except (ModelLoadError, SimulationError, ValueError) as exc:
        console.print(f"[red]Simulation failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    if format == "json":
        rendered = to_json(result)
    elif format == "markdown":
        rendered = simulation_markdown(result)
    elif format == "html":
        rendered = to_html(result)
    elif format == "terminal":
        summary = result["summary"]
        console.print(Panel(
            f"[bold]{result['scenario']['name']}[/bold]\n"
            f"Affected: [yellow]{summary['affected_count']}[/yellow]  "
            f"Degraded: [yellow]{summary['degraded_count']}[/yellow]  "
            f"Unavailable: [red]{summary['unavailable_count']}[/red]",
            title="Simulation result",
        ))
        table = Table()
        table.add_column("Component")
        table.add_column("Final state")
        for component, state in sorted(result["states"].items()):
            color = {"HEALTHY": "green", "DEGRADED": "yellow", "UNAVAILABLE": "red"}[state]
            table.add_row(component, f"[{color}]{state}[/{color}]")
        console.print(table)
        if result["trace"]:
            console.print("[bold]Propagation trace[/bold]")
            for event in result["trace"]:
                console.print(f"  {event['iteration']}. {event['component']}: {event['previous_state']} → {event['new_state']} ({event['explanation']})")
        return
    else:
        console.print("[red]Unsupported format. Choose terminal, json, markdown, or html.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)


@app.command()
def check(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True),
    policies: Path = typer.Option(..., "--policies", "-p", exists=True, readable=True),
    scenarios: Path = typer.Option(..., "--scenarios", "-s", exists=True, file_okay=False, dir_okay=True, readable=True),
    output: Path | None = typer.Option(None, "--output", "-o"),
    sarif_output: Path | None = typer.Option(None, "--sarif-output", help="Optional SARIF 2.1.0 report for code scanning."),
) -> None:
    """Run resilience contracts against scenario YAML files in a directory."""
    try:
        architecture = load_architecture(model)
        policy_file = load_policies(policies)
        scenario_models = {}
        for path in sorted([*scenarios.glob("*.yaml"), *scenarios.glob("*.yml")]):
            scenario_model = load_scenario(path)
            if scenario_model.id in scenario_models:
                raise ModelLoadError(f"Duplicate scenario ID {scenario_model.id!r} in {path}")
            scenario_models[scenario_model.id] = scenario_model
        result = evaluate_contracts(architecture, policy_file, scenario_models)
    except (ModelLoadError, ValueError) as exc:
        console.print(f"[red]Contract check failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    rendered = to_json(result)
    if sarif_output:
        sarif_output.parent.mkdir(parents=True, exist_ok=True)
        sarif_output.write_text(to_json(contracts_to_sarif(result)), encoding="utf-8")
    if output:
        _write_or_print(rendered, output)
        summary = result["summary"]
        console.print(f"Contracts: {summary['passed']} passed, {summary['failed']} failed.")
    else:
        # Rich applies terminal-width wrapping; raw stdout is required for valid machine JSON.
        sys.stdout.write(rendered + "\n")
    if result["summary"]["failed"]:
        raise typer.Exit(code=1)



@app.command("cut-sets")
def cut_sets_command(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    max_order: int = typer.Option(3, "--max-order", min=1, max=5, help="Maximum number of simultaneous component failures in a cut set."),
    max_scenarios: int = typer.Option(2000, "--max-scenarios", min=1, max=100000, help="Hard simulation budget, including the baseline."),
    max_combinations: int = typer.Option(20000, "--max-combinations", min=1, max=250000, help="Hard candidate-combination search budget."),
    format: str = typer.Option("terminal", "--format", help="terminal, json, or markdown."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional report destination."),
) -> None:
    """Find bounded, inclusion-minimal component failure sets for critical capabilities."""
    try:
        result = find_minimal_cut_sets(
            load_architecture(model), max_order=max_order, max_scenarios=max_scenarios,
            max_combinations=max_combinations,
        )
    except (ModelLoadError, SimulationError, ValueError) as exc:
        console.print(f"[red]Cut-set analysis failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    if format == "json":
        rendered = to_json(result)
    elif format == "markdown":
        lines = [
            "# ImpactGraph minimal component cut sets",
            "",
            f"- Complete: **{result['complete']}**",
            f"- Scenarios evaluated: **{result['scenarios_evaluated']}** / {result['max_scenarios']}",
            f"- Candidate combinations considered: **{result['combinations_considered']}** / {result['max_combinations']}",
            f"- Maximum order: **{result['max_order']}**",
            "",
            "| Capability | Order | Components |",
            "|---|---:|---|",
        ]
        for item in result.get("cut_sets", []):
            lines.append(f"| `{item['capability']}` | {item['order']} | {', '.join(f'`{x}`' for x in item['components'])} |")
        if not result["complete"]:
            lines.extend(["", f"> Incomplete: {result['reason']}"])
        lines.extend(["", "No failure probabilities or availability percentages are inferred."])
        rendered = "\n".join(lines) + "\n"
    elif format == "terminal":
        table = Table(title="Minimal component cut sets")
        table.add_column("Capability")
        table.add_column("Order", justify="right")
        table.add_column("Components")
        for item in result.get("cut_sets", []):
            table.add_row(item["capability"], str(item["order"]), ", ".join(item["components"]))
        console.print(table)
        console.print(
            f"Scenarios: {result['scenarios_evaluated']}/{result['max_scenarios']} · "
            f"Combinations: {result['combinations_considered']}/{result['max_combinations']} · "
            f"Complete: {'yes' if result['complete'] else 'NO'}"
        )
        if not result["complete"]:
            console.print(f"[yellow]{result['reason']}[/yellow]")
        if not result.get("cut_sets"):
            console.print("No minimal component cut sets found within the evaluated scope.")
        if output:
            _write_or_print(to_json(result), output)
        return
    else:
        console.print("[red]Unsupported format. Choose terminal, json, or markdown.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)
    if not result["complete"]:
        raise typer.Exit(code=3)


@app.command()
def graph(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True),
    output: Path = typer.Option(Path("architecture.mmd"), "--output", "-o"),
) -> None:
    """Export the architecture as a Mermaid flowchart."""
    architecture = load_architecture(model)
    rendered = to_mermaid(architecture.model_dump(mode="json"))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(rendered, encoding="utf-8")
    console.print(f"Wrote Mermaid graph to [bold]{output}[/bold]")


@app.command()
def serve(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True),
    host: str = typer.Option("127.0.0.1", help="Bind address. Remote binding requires --allow-remote."),
    port: int = typer.Option(8000, min=1, max=65535),
    allow_remote: bool = typer.Option(False, "--allow-remote", help="Explicitly allow binding beyond loopback; add your own network controls."),
) -> None:
    """Start the read-only local API used by the web interface."""
    try:
        address = ipaddress.ip_address(host)
        if not address.is_loopback and not allow_remote:
            console.print("[red]Refusing non-loopback bind. Use --allow-remote only on a trusted, protected network.[/red]")
            raise typer.Exit(code=2)
    except ValueError:
        if host not in {"localhost"} and not allow_remote:
            console.print("[red]Host is not a loopback address. Use --allow-remote only on a trusted, protected network.[/red]")
            raise typer.Exit(code=2) from None
    try:
        import uvicorn

        from .api import create_app
        load_architecture(model)
        api_token = os.environ.get("IMPACTGRAPH_API_TOKEN") if allow_remote else None
        if allow_remote and (not api_token or len(api_token) < 32):
            console.print(
                "[red]Remote binding requires an IMPACTGRAPH_API_TOKEN of at least 32 characters. "
                "Use a randomly generated secret and terminate TLS at a trusted reverse proxy.[/red]"
            )
            raise typer.Exit(code=2)
    except ImportError as exc:
        console.print("[red]Install the web extra: pip install 'impactgraph-resilience[web]'[/red]")
        raise typer.Exit(code=2) from exc
    except (ModelLoadError, ValueError) as exc:
        console.print(f"[red]Invalid model:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    console.print(Panel(
        f"API: http://{host}:{port}/api/v1\nDocs: http://{host}:{port}/docs\nModel: {model}\n"
        f"Remote token required: {'yes' if api_token else 'no (loopback only)' }",
        title="ImpactGraph local server",
    ))
    uvicorn.run(
        create_app(model, api_token=api_token), host=host, port=port, log_level="info",
        limit_concurrency=16, timeout_keep_alive=5, timeout_graceful_shutdown=10,
        access_log=False,
    )



@app.command("diff")
def diff_command(
    before: Path = typer.Option(..., "--before", exists=True, readable=True, help="Baseline architecture YAML."),
    after: Path = typer.Option(..., "--after", exists=True, readable=True, help="Proposed architecture YAML."),
    format: str = typer.Option("terminal", "--format", help="terminal, json, or markdown."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional report destination."),
    fail_on_regression: bool = typer.Option(False, "--fail-on-regression", help="Exit with code 1 when the comparison detects a resilience regression."),
    max_scenarios: int = typer.Option(500, "--max-scenarios", min=1, max=10000, help="Maximum simulations per compared architecture."),
) -> None:
    """Compare architecture models and detect single-fault resilience regressions."""
    try:
        result = diff_architectures(
            load_architecture(before), load_architecture(after), max_scenarios=max_scenarios,
        )
    except (ModelLoadError, SimulationError, ValueError) as exc:
        console.print(f"[red]Diff failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    if format == "json":
        rendered = to_json(result)
    elif format == "markdown":
        rendered = diff_markdown(result)
    elif format == "terminal":
        summary = result["summary"]
        table = Table(title="ImpactGraph architecture diff")
        table.add_column("Metric")
        table.add_column("Value", justify="right")
        for key, label in [
            ("added_components", "Added components"),
            ("removed_components", "Removed components"),
            ("changed_components", "Changed components"),
            ("added_dependency_groups", "Added dependency groups"),
            ("removed_dependency_groups", "Removed dependency groups"),
            ("added_failure_domains", "Added failure domains"),
            ("removed_failure_domains", "Removed failure domains"),
            ("changed_failure_domains", "Changed failure domains"),
            ("resilience_regressions", "Resilience regressions"),
            ("resilience_improvements", "Resilience improvements"),
            ("failure_domain_regressions", "Failure-domain regressions"),
            ("failure_domain_improvements", "Failure-domain improvements"),
            ("new_single_points_of_failure", "New single points of failure"),
        ]:
            table.add_row(label, str(summary[key]))
        console.print(table)
        for item in result["resilience"]["regressions"]:
            console.print(f"[red]REGRESSION[/red] {item['fault_target']} → {item['capability']}: {item['before_state']} → {item['after_state']}")
        for item in result["resilience"]["failure_domain_regressions"]:
            console.print(f"[red]DOMAIN REGRESSION[/red] {item['failure_domain']} → {item['capability']}: {item['before_state']} → {item['after_state']}")
        if not result["resilience"]["simulation_comparison_supported"]:
            console.print(f"[yellow]Resilience comparison incomplete:[/yellow] {result['resilience']['simulation_error']}")
        if output:
            _write_or_print(diff_markdown(result), output)
        if fail_on_regression and not result["resilience"]["simulation_comparison_supported"]:
            raise typer.Exit(code=2)
        if fail_on_regression and (
            result["summary"]["resilience_regressions"]
            or result["summary"]["failure_domain_regressions"]
        ):
            raise typer.Exit(code=1)
        return
    else:
        console.print("[red]Unsupported format. Choose terminal, json, or markdown.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)
    if fail_on_regression and not result["resilience"]["simulation_comparison_supported"]:
        raise typer.Exit(code=2)
    if fail_on_regression and (
        result["summary"]["resilience_regressions"]
        or result["summary"]["failure_domain_regressions"]
    ):
        raise typer.Exit(code=1)



@app.command("simulate-observed")
def simulate_observed_command(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    scenario: Path = typer.Argument(..., exists=True, readable=True, help="Scenario YAML file."),
    observations: Path = typer.Option(..., "--observations", exists=True, readable=True, help="JSON report written by observe-prometheus."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional simulation report destination."),
    format: str = typer.Option("json", "--format", help="json or markdown."),
) -> None:
    """Replay a saved Prometheus observation report as the simulation baseline."""
    try:
        if observations.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Observation report exceeds the 4 MiB safety limit")
        payload = json.loads(
            observations.read_text(encoding="utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("components"), dict):
            raise ValueError("Observation report must contain a components object")
        observed_states: dict[str, State] = {}
        for component_id, observation in payload["components"].items():
            if not isinstance(component_id, str) or not component_id:
                raise ValueError("Observation report contains an invalid component ID")
            if not isinstance(observation, dict) or "state" not in observation:
                raise ValueError(f"Observation for component {component_id!r} must contain a state")
            observed_states[component_id] = State(observation["state"])
        if not observed_states:
            raise ValueError("Observation report contains no usable component states")
        architecture = load_architecture(model)
        scenario_model = load_scenario(scenario)
        result = SimulationEngine(architecture).run(
            scenario_model,
            initial_states=observed_states,
        ).to_dict()
    except (ModelLoadError, SimulationError, ValueError, OSError, UnicodeDecodeError) as exc:
        console.print(f"[red]Observed-state simulation failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    if format == "json":
        rendered = to_json(result)
    elif format == "markdown":
        rendered = simulation_markdown(result)
    else:
        console.print("[red]Unsupported format. Choose json or markdown.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)


@app.command("monte-carlo")
def monte_carlo_command(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    request_file: Path = typer.Argument(..., exists=True, readable=True, help="JSON file containing Monte Carlo parameters and component reliability profiles."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional JSON or Markdown report destination."),
    format: str = typer.Option("json", "--format", help="json or markdown."),
) -> None:
    """Estimate availability under explicit, seeded exponential failure/repair assumptions."""
    try:
        if request_file.stat().st_size > 256 * 1024:
            raise ValueError("Monte Carlo request JSON exceeds the 256 KiB safety limit")
        payload = json.loads(
            request_file.read_text(encoding="utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
        )
        request = MonteCarloRequest.model_validate(payload)
        architecture = load_architecture(model)
        report = run_monte_carlo(architecture, request).model_dump(mode="json")
    except (ModelLoadError, SimulationError, ValueError, OSError) as exc:
        console.print(f"[red]Monte Carlo simulation failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    if format == "json":
        rendered = to_json(report)
    elif format == "markdown":
        summary = report["summary"]
        lines = [
            "# ImpactGraph Monte Carlo availability estimate",
            "",
            f"- Seed: **{report['seed']}**",
            f"- Horizon: **{summary['horizon_hours']} hours**",
            f"- Trials: **{summary['trials']}**",
            f"- Sample interval: **{summary['sample_interval_minutes']} minutes**",
            f"- System availability: **{report['system_availability']:.6f}**",
            f"- Approximate 95% confidence interval: **{report['system_availability_ci95']['lower']:.6f}–{report['system_availability_ci95']['upper']:.6f}**",
            "",
            "## Component estimates",
            "",
            "| Component | Mean available | P05 | P50 | P95 | Degraded fraction | Unavailable fraction |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for component_id, values in sorted(report["components"].items()):
            lines.append(
                f"| {component_id} | {values['mean']:.6f} | {values['p05']:.6f} | "
                f"{values['p50']:.6f} | {values['p95']:.6f} | "
                f"{values['degraded_fraction']:.6f} | {values['unavailable_fraction']:.6f} |"
            )
        lines.extend(["", "## Assumptions and limitations", ""])
        lines.extend(f"- {warning}" for warning in report["warnings"])
        rendered = "\n".join(lines) + "\n"
    else:
        console.print("[red]Unsupported format. Choose json or markdown.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)


@app.command("observe-prometheus")
def observe_prometheus_command(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    snapshot: Path = typer.Argument(..., exists=True, readable=True, help="Prometheus text exposition snapshot."),
    mapping: Path | None = typer.Option(None, "--mapping", exists=True, readable=True, help="Optional JSON observation mapping."),
    observed_at_ms: int | None = typer.Option(None, "--observed-at-ms", min=0, max=MAX_OBSERVATION_TIMESTAMP_MS, help="Snapshot capture time as Unix milliseconds; defaults to now."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional JSON report destination."),
) -> None:
    """Import a local Prometheus text snapshot using explicit status mappings."""
    try:
        architecture = load_architecture(model)
        if snapshot.stat().st_size > MAX_PROMETHEUS_BYTES:
            raise ValueError(f"Prometheus snapshot exceeds the {MAX_PROMETHEUS_BYTES}-byte limit")
        exposition = snapshot.read_text(encoding="utf-8")
        if mapping and mapping.stat().st_size > 64 * 1024:
            raise ValueError("Prometheus mapping JSON exceeds the 64 KiB limit")
        selected_mapping = (
            PrometheusObservationMapping.model_validate(
                json.loads(mapping.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicate_json_keys)
            )
            if mapping else None
        )
        capture_time = observed_at_ms if observed_at_ms is not None else time.time_ns() // 1_000_000
        report = observe_prometheus_snapshot(
            architecture,
            exposition,
            observed_at_ms=capture_time,
            mapping=selected_mapping,
        )
    except (ModelLoadError, ValueError, OSError) as exc:
        console.print(f"[red]Prometheus snapshot import failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    _write_or_print(to_json(report.model_dump(mode="json")), output)


@app.command("simulate-timeline")
def simulate_timeline(
    model: Path = typer.Option(..., "--model", "-m", exists=True, readable=True, help="Architecture YAML file."),
    scenario: Path = typer.Argument(..., exists=True, readable=True, help="Temporal scenario YAML file."),
    format: str = typer.Option("json", "--format", help="json or markdown."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Optional output file."),
) -> None:
    """Run deterministic fault and recovery events across a bounded timeline."""
    try:
        timeline = load_temporal_scenario(scenario)
        result = TemporalSimulationEngine(load_architecture(model)).run(timeline).to_dict()
    except (ModelLoadError, SimulationError, ValueError) as exc:
        console.print(f"[red]Temporal simulation failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    if format == "json":
        rendered = to_json(result)
    elif format == "markdown":
        lines = [
            f"# Temporal simulation: {result['scenario']['name']}",
            "",
            f"- Duration: {result['summary']['duration_ms']} ms",
            f"- Samples: {result['summary']['sample_count']}",
            "",
            "## Time in each state",
            "",
            "| Component | Healthy (ms) | Degraded (ms) | Unavailable (ms) |",
            "|---|---:|---:|---:|",
        ]
        for component_id, durations in result["duration_by_component_ms"].items():
            lines.append(
                f"| {component_id} | {durations['HEALTHY']} | "
                f"{durations['DEGRADED']} | {durations['UNAVAILABLE']} |"
            )
        rendered = "\n".join(lines) + "\n"
    else:
        console.print("[red]Unsupported format. Choose json or markdown.[/red]")
        raise typer.Exit(code=2)
    _write_or_print(rendered, output)


def _write_or_print(content: str, output: Path | None) -> None:
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
        console.print(f"Wrote report to [bold]{output}[/bold]")
    else:
        # Machine-readable formats must never be wrapped or decorated by Rich.
        sys.stdout.write(content)
        if not content.endswith("\n"):
            sys.stdout.write("\n")
