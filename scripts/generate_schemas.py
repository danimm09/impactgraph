"""Generate or verify JSON Schemas from the Pydantic domain models."""
from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path

from impactgraph_resilience.models import Architecture, PolicyFile, Scenario
from impactgraph_resilience.observability import PrometheusObservationMapping
from impactgraph_resilience.reliability import MonteCarloRequest
from impactgraph_resilience.temporal import TemporalScenario

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIRS = (
    ROOT / "schemas",
    ROOT / "src/impactgraph_resilience/resources/schemas",
)
SCHEMA_MODELS = [
    ("architecture.schema.json", Architecture),
    ("scenario.schema.json", Scenario),
    ("resilience.schema.json", PolicyFile),
    ("temporal.schema.json", TemporalScenario),
    ("observability.schema.json", PrometheusObservationMapping),
    ("monte-carlo.schema.json", MonteCarloRequest),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if checked-in schemas are stale; do not write files.")
    args = parser.parse_args()
    for directory in SCHEMA_DIRS:
        directory.mkdir(parents=True, exist_ok=True)

    stale: list[str] = []
    for directory in SCHEMA_DIRS:
        for filename, model in SCHEMA_MODELS:
            target = directory / filename
            generated = json.dumps(model.model_json_schema(), indent=2) + "\n"
            label = target.relative_to(ROOT)
            if args.check:
                if not target.is_file():
                    stale.append(str(label))
                    print(f"Missing schema: {label}")
                else:
                    actual = target.read_text(encoding="utf-8")
                    if actual != generated:
                        stale.append(str(label))
                        print(f"Schema diff for {label}:")
                        print("".join(difflib.unified_diff(
                            actual.splitlines(keepends=True),
                            generated.splitlines(keepends=True),
                            fromfile=str(label),
                            tofile=f"generated/{filename}",
                        )))
                    else:
                        print(f"Verified {label}")
            else:
                target.write_text(generated, encoding="utf-8")
                print(f"Generated {label}")

    if stale:
        print("Stale or missing schema(s): " + ", ".join(stale))
        print("Run `python scripts/generate_schemas.py` and commit the updated files.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
