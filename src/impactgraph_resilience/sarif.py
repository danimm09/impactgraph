"""SARIF 2.1.0 export for failed resilience contracts."""
from __future__ import annotations

from typing import Any


def contracts_to_sarif(report: dict[str, Any]) -> dict[str, Any]:
    """Convert a contract report into SARIF results for failed policy/scenario pairs."""
    failed = [item for item in report.get("results", []) if item.get("status") == "FAIL"]
    rules: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for item in failed:
        policy_id = str(item["policy_id"])
        rules.setdefault(policy_id, {
            "id": policy_id,
            "shortDescription": {"text": f"ImpactGraph resilience policy {policy_id}"},
        })
        results.append({
            "ruleId": policy_id,
            "level": "error",
            "message": {
                "text": f"Scenario {item['scenario_id']}: {item['explanation']}",
            },
            "properties": {
                "scenarioId": item["scenario_id"],
                "status": item["status"],
            },
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "ImpactGraph Resilience",
                "informationUri": "https://github.com/danimm09/impactgraph",
                "rules": list(rules.values()),
            }},
            "results": results,
        }],
    }
