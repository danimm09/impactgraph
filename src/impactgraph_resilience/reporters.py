"""Machine- and human-readable report renderers."""
from __future__ import annotations

import html
import json
from typing import Any


def to_json(data: Any, *, pretty: bool = True) -> str:
    return json.dumps(data, indent=2 if pretty else None, sort_keys=True, ensure_ascii=False)


def _markdown_text(value: Any) -> str:
    """Render one untrusted value as inert, single-line Markdown text."""
    normalized = " ".join(str(value).split())
    escaped = html.escape(normalized, quote=False)
    for character in ("~", "\\", chr(96), "*", "_", "{", "}", "[", "]", "(", ")", "#", "+", "-", ".", "!", "|", ">"):
        escaped = escaped.replace(character, "\\" + character)
    return escaped


def simulation_markdown(data: dict[str, Any]) -> str:
    summary = data["summary"]
    lines = [
        f"# Simulation: {_markdown_text(data['scenario']['name'])}", "",
        f"- Scenario ID: `{data['scenario']['id']}`",
        f"- Components: **{summary['component_count']}**",
        f"- Affected: **{summary['affected_count']}**",
        f"- Degraded: **{summary['degraded_count']}**",
        f"- Unavailable: **{summary['unavailable_count']}**", "",
        "## Component states", "", "| Component | State |", "|---|---|",
    ]
    lines.extend(f"| `{name}` | **{state}** |" for name, state in sorted(data["states"].items()))
    lines += ["", "## Propagation trace", ""]
    if not data["trace"]:
        lines.append("No state transitions were required.")
    else:
        for event in data["trace"]:
            lines.append(
                f"- Iteration {event['iteration']}: `{event['component']}` "
                f"{event['previous_state']} → **{event['new_state']}** — {_markdown_text(event['explanation'])}"
            )
    lines += ["", "> Results describe the supplied model and configured assumptions; they are not production observations.", ""]
    return "\n".join(lines)


def analysis_markdown(data: dict[str, Any]) -> str:
    summary = data["summary"]
    lines = [
        "# ImpactGraph Architecture Analysis", "",
        f"- Components: **{summary['components']}**",
        f"- Dependency groups: **{summary['dependency_groups']}**",
        f"- Critical capabilities: **{summary['critical_capabilities']}**",
        f"- Single points of failure: **{summary['single_points_of_failure']}**",
        f"- Findings: **{summary['findings']}**",
        f"- Analysis complete: **{'yes' if data.get('analysis_complete', True) else 'no'}**", "", "## Findings", "",
    ]
    if not data["findings"]:
        lines.append("No findings were produced by the configured checks.")
    for finding in data["findings"]:
        lines += [
            f"### [{_markdown_text(finding['severity']).upper()}] {_markdown_text(finding['title'])}", "",
            _markdown_text(finding["description"]), "",
            f"**Affected:** {', '.join(f'`{item}`' for item in finding['affected_components'])}", "",
            f"**Recommendation:** {_markdown_text(finding['recommendation'])}", "",
        ]
    lines += ["## Assumptions", ""]
    lines.extend(f"- {_markdown_text(item)}" for item in data["assumptions"])
    lines.append("")
    return "\n".join(lines)


def to_html(data: dict[str, Any]) -> str:
    """Render a self-contained, safely escaped simulation report."""
    scenario = html.escape(str(data["scenario"]["name"]), quote=True)
    scenario_id = html.escape(str(data["scenario"]["id"]), quote=True)
    valid_states = {"healthy", "degraded", "unavailable"}
    cards = "".join(
        (
            f"<tr><td>{html.escape(str(component), quote=True)}</td>"
            f'<td class="{str(state).lower() if str(state).lower() in valid_states else "unknown"}">'
            f"{html.escape(str(state), quote=True)}</td></tr>"
        )
        for component, state in sorted(data["states"].items())
    )
    traces = "".join(
        f"<li><strong>{html.escape(str(event['component']), quote=True)}</strong>: "
        f"{html.escape(str(event['previous_state']), quote=True)} → "
        f"<strong>{html.escape(str(event['new_state']), quote=True)}</strong> — "
        f"{html.escape(str(event['explanation']), quote=True)}</li>"
        for event in data["trace"]
    ) or "<li>No state transitions were required.</li>"
    summary = {
        key: html.escape(str(value), quote=True)
        for key, value in data["summary"].items()
    }
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>ImpactGraph report — {scenario}</title>
<style>
:root{{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui;background:#0b1020;color:#e5e7eb}}
body{{max-width:980px;margin:48px auto;padding:0 24px}}h1{{font-size:2rem}}.muted{{color:#9ca3af}}
.cards{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}}.card{{background:#151d30;border:1px solid #28344b;border-radius:12px;padding:16px}}
.card strong{{display:block;font-size:1.6rem;margin-top:8px}}table{{width:100%;border-collapse:collapse;margin-top:16px}}td,th{{text-align:left;padding:10px;border-bottom:1px solid #28344b}}
.healthy{{color:#4ade80}}.degraded{{color:#fbbf24}}.unavailable{{color:#fb7185}}li{{margin:10px 0;line-height:1.5}}
@media(max-width:650px){{.cards{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
</style></head><body>
<p class="muted">IMPACTGRAPH / SIMULATION REPORT</p><h1>{scenario}</h1>
<p class="muted">Scenario ID: {scenario_id}</p>
<div class="cards"><div class="card">Components<strong>{summary['component_count']}</strong></div>
<div class="card">Affected<strong>{summary['affected_count']}</strong></div>
<div class="card">Degraded<strong>{summary['degraded_count']}</strong></div>
<div class="card">Unavailable<strong>{summary['unavailable_count']}</strong></div></div>
<h2>Component states</h2><table><thead><tr><th>Component</th><th>State</th></tr></thead><tbody>{cards}</tbody></table>
<h2>Propagation trace</h2><ol>{traces}</ol>
<p class="muted">Results describe the supplied model and configured assumptions; they are not production observations.</p>
</body></html>"""


def _mermaid_text(value: Any) -> str:
    """Escape untrusted labels for Mermaid's quoted HTML-like node syntax."""
    normalized = " ".join(str(value).split())
    return html.escape(normalized, quote=True).replace("`", "&#96;")


def to_mermaid(architecture: dict[str, Any]) -> str:
    components = sorted(architecture["components"], key=lambda item: item["id"])
    groups = architecture.get("dependency_groups", [])
    node_ids = {component["id"]: f"n{index}" for index, component in enumerate(components)}
    lines = ["flowchart LR"]
    for component in components:
        label = component.get("name") or component["id"]
        safe_label = _mermaid_text(label)
        safe_id = _mermaid_text(component["id"])
        kind = _mermaid_text(component["kind"])
        lines.append(f'  {node_ids[component["id"]]}["{safe_label}<br/>{safe_id} · {kind}"]')
    for group in sorted(groups, key=lambda item: item["id"]):
        edge_label = _mermaid_text(group["mode"])
        for provider in sorted(group["providers"]):
            lines.append(
                f'  {node_ids[group["consumer"]]} -->|{edge_label}| {node_ids[provider]}'
            )
    return "\n".join(lines) + "\n"


def diff_markdown(data: dict[str, Any]) -> str:
    """Render a readable architecture change and resilience comparison report."""
    summary = data["summary"]
    structural = data["structural_changes"]
    resilience = data["resilience"]
    lines = [
        "# ImpactGraph Architecture Diff", "",
        f"- Added components: **{summary['added_components']}**",
        f"- Removed components: **{summary['removed_components']}**",
        f"- Changed components: **{summary['changed_components']}**",
        f"- Added dependency groups: **{summary['added_dependency_groups']}**",
        f"- Removed dependency groups: **{summary['removed_dependency_groups']}**",
        f"- Changed dependency groups: **{summary['changed_dependency_groups']}**",
        f"- Added failure domains: **{summary['added_failure_domains']}**",
        f"- Removed failure domains: **{summary['removed_failure_domains']}**",
        f"- Changed failure domains: **{summary['changed_failure_domains']}**",
        f"- Baseline resilience regressions: **{summary.get('baseline_resilience_regressions', 0)}**",
        f"- Baseline resilience improvements: **{summary.get('baseline_resilience_improvements', 0)}**",
        f"- Resilience regressions: **{summary['resilience_regressions']}**",
        f"- Resilience improvements: **{summary['resilience_improvements']}**",
        f"- Failure-domain regressions: **{summary.get('failure_domain_regressions', 0)}**",
        f"- Failure-domain improvements: **{summary.get('failure_domain_improvements', 0)}**", "",
        "## Component changes", "",
    ]
    for key in ("added", "removed"):
        lines.append(f"### {key.title()}")
        lines.extend(f"- `{item}`" for item in structural["components"][key])
        if not structural["components"][key]:
            lines.append("- None")
        lines.append("")
    lines.append("### Modified components")
    for item in structural["components"]["changed"]:
        lines.append(f"- `{item['id']}`")
    if not structural["components"]["changed"]:
        lines.append("- None")
    lines += ["", "## Failure-domain hierarchy changes", ""]
    for key in ("added", "removed"):
        lines.append(f"### {key.title()}")
        lines.extend(f"- `{item}`" for item in structural["failure_domains"][key])
        if not structural["failure_domains"][key]:
            lines.append("- None")
        lines.append("")
    lines.append("### Modified domains")
    for item in structural["failure_domains"]["changed"]:
        before_parent = item["before"].get("parent_id") or "root"
        after_parent = item["after"].get("parent_id") or "root"
        lines.append(f"- `{item['id']}`: `{before_parent}` → `{after_parent}`")
    if not structural["failure_domains"]["changed"]:
        lines.append("- None")
    lines += ["", "## Resilience changes", ""]
    if not resilience["simulation_comparison_supported"]:
        lines.append(f"Simulation comparison was not supported: {_markdown_text(resilience['simulation_error'])}")
    for heading, key in (
        ("Baseline critical-capability regressions", "baseline_regressions"),
        ("Baseline critical-capability improvements", "baseline_improvements"),
    ):
        lines += [f"### {heading}"]
        for item in resilience.get(key, []):
            lines.append(
                f"- `{item['capability']}`: "
                f"{item['before_state']} → **{item['after_state']}**"
            )
        if not resilience.get(key):
            lines.append("- None")
        lines.append("")
    for heading, key in (("Regressions", "regressions"), ("Improvements", "improvements")):
        lines += [f"### {heading}"]
        for item in resilience[key]:
            lines.append(
                f"- Component `{item['fault_target']}` → `{item['capability']}`: "
                f"{item['before_state']} → **{item['after_state']}**"
            )
        if not resilience[key]:
            lines.append("- None")
        lines.append("")
    for heading, key in (("Failure-domain regressions", "failure_domain_regressions"),
                          ("Failure-domain improvements", "failure_domain_improvements")):
        lines += [f"### {heading}"]
        for item in resilience.get(key, []):
            lines.append(
                f"- Domain `{item['failure_domain']}` → `{item['capability']}`: "
                f"{item['before_state']} → **{item['after_state']}**"
            )
        if not resilience.get(key):
            lines.append("- None")
        lines.append("")
    uncompared = resilience.get("uncompared_failure_domains", {})
    added_uncompared = uncompared.get("added_in_after", [])
    removed_uncompared = uncompared.get("removed_from_after", [])
    lines += [
        "### Failure-domain comparison scope",
        f"- Shared failure domains compared: **{resilience.get('compared_failure_domains', 0)}**",
        "- Added domains not compared: "
        + (", ".join(f"`{item}`" for item in added_uncompared) or "None"),
        "- Removed domains not compared: "
        + (", ".join(f"`{item}`" for item in removed_uncompared) or "None"),
        "",
    ]
    lines += ["## Assumptions", "", *[f"- {_markdown_text(item)}" for item in data["assumptions"]], ""]
    return "\n".join(lines)
