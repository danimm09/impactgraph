# Contributing

Thanks for considering a contribution. ImpactGraph is an alpha project; behavior and schemas may change between minor versions.

## Before opening an issue

- Search existing issues and discussions.
- Include a minimal architecture and scenario when reporting a simulation bug.
- State expected state transitions and why the current result is incorrect.
- Do not include production credentials, customer data, or sensitive topology details.

## Development setup

```bash
uv sync --extra web --extra dev
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```

For the frontend:

```bash
cd web
npm install
npm run typecheck
npm run build
```

Run the bundled example and the synthetic benchmark before changing simulation or graph code:

```bash
uv run impactgraph example --output /tmp/impactgraph-example
uv run impactgraph check --model /tmp/impactgraph-example/impactgraph.yaml --policies /tmp/impactgraph-example/policies/resilience.yaml --scenarios /tmp/impactgraph-example/scenarios
PYTHONPATH=src python benchmarks/propagation.py --sizes 100,300 --runs 3
```

## Pull request expectations

- Add regression tests for behavioral changes and property tests for general invariants.
- Update configuration, API, or algorithm documentation when semantics change.
- Keep the core independent from the web frontend.
- Preserve deterministic behavior unless a feature explicitly introduces seeded randomness.
- Avoid arbitrary risk scores or unsupported probability claims.
- Keep import provenance explicit; do not silently treat weak signals as guaranteed runtime dependencies.
- Describe breaking schema/API changes and migration requirements clearly.
- Include benchmark environment and graph shape for performance claims.

## Code style

Python is linted and formatted with Ruff. The package uses type hints and includes `py.typed`; mypy is available in the development extra for contributors working on typing improvements. Frontend code uses TypeScript. Keep modules focused and public APIs documented.
