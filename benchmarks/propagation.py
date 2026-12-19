"""Reproducible synthetic simulator/analysis benchmark (no universal claims)."""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
from datetime import datetime, timezone

from impactgraph_resilience.analysis import analyze_architecture
from impactgraph_resilience.models import Architecture, Scenario
from impactgraph_resilience.simulation import SimulationEngine


def make_chain(size: int, *, reverse_names: bool = False) -> tuple[Architecture, Scenario]:
    if size < 1:
        raise ValueError("size must be positive")
    ids = [
        f"service-{(size - index - 1) if reverse_names else index:05d}"
        for index in range(size)
    ]
    components = [{"id": component_id, "kind": "service"} for component_id in ids]
    components.append({"id": "purchase-capability", "kind": "capability", "criticality": "critical"})
    groups = [
        {
            "id": f"dependency-{index:05d}",
            "consumer": ids[index + 1],
            "providers": [ids[index]],
            "mode": "all",
            "on_below_threshold": "fail_closed",
        }
        for index in range(size - 1)
    ]
    groups.append({
        "id": "capability-entrypoint",
        "consumer": "purchase-capability",
        "providers": [ids[-1]],
        "mode": "all",
        "on_below_threshold": "fail_closed",
    })
    architecture = Architecture.model_validate({
        "version": 1,
        "components": components,
        "dependency_groups": groups,
    })
    scenario = Scenario.model_validate({
        "version": 1,
        "scenario": {"id": "chain-failure", "name": "Synthetic chain failure"},
        "faults": [{"target": ids[0], "state": "UNAVAILABLE"}],
    })
    return architecture, scenario


def median_run(function, runs: int) -> tuple[float, list[float]]:
    durations = []
    for _ in range(runs):
        started = time.perf_counter()
        function()
        durations.append(time.perf_counter() - started)
    return statistics.median(durations), durations


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="100,500,1000", help="Comma-separated component counts")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--skip-analysis", action="store_true", help="Skip the exhaustive single-failure and domain analysis pass")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    try:
        sizes = [int(item.strip()) for item in args.sizes.split(",") if item.strip()]
    except ValueError:
        parser.error("--sizes must contain comma-separated positive integers")
    if not sizes or any(size < 1 for size in sizes):
        parser.error("all component sizes must be positive")

    results = []
    for size in sizes:
        for reverse_names in (False, True):
            architecture, scenario = make_chain(size, reverse_names=reverse_names)
            engine = SimulationEngine(architecture)
            sim_median, sim_durations = median_run(lambda: engine.run(scenario), args.runs)
            item = {
                "service_components": size,
                "total_components": size + 1,
                "dependency_groups": len(architecture.dependency_groups),
                "identifier_order": "reverse-topological" if reverse_names else "topological",
                "simulation": {"runs": args.runs, "durations_seconds": sim_durations, "median_seconds": sim_median},
            }
            if not args.skip_analysis:
                analysis_median, analysis_durations = median_run(
                    lambda: analyze_architecture(architecture, max_scenarios=size + 1), args.runs
                )
                item["analysis"] = {
                    "runs": args.runs,
                    "durations_seconds": analysis_durations,
                    "median_seconds": analysis_median,
                }
            results.append(item)

    print(json.dumps({
        "benchmark": "impactgraph-dag-propagation-and-analysis",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "results": results,
        "note": "Synthetic local measurements. Do not compare across machines without matching graph shapes and environments.",
    }, indent=2))


if __name__ == "__main__":
    main()
