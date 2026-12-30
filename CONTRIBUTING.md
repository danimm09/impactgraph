# Contributing

Thanks for considering a contribution. ImpactGraph is a pre-release project; schemas and behavior may change before the stable 1.0 line.

## Before opening an issue

- Search existing issues and pull requests for duplicates.
- For a simulation bug, include a minimal architecture and scenario that reproduce it.
- Describe the expected state transitions and why the current result is incorrect.
- Include the exact command, platform, Python version, and relevant output.
- Never include production credentials, customer data, private keys, or sensitive topology.

## Development setup

Use the committed lockfiles so local results match CI:

~~~bash
uv sync --locked --extra web --extra dev
uv run pytest --cov=impactgraph_resilience --cov-report=term-missing
uv run ruff check src tests
uv run python scripts/generate_schemas.py --check
~~~

For the frontend:

~~~bash
cd web
npm ci
npm audit --audit-level=high
npm run test
npm run typecheck
npm run build
~~~

Run the bundled example and the synthetic benchmark before changing simulation or graph code:

~~~bash
uv run impactgraph example --output /tmp/impactgraph-example
uv run impactgraph check --model /tmp/impactgraph-example/impactgraph.yaml --policies /tmp/impactgraph-example/policies/resilience.yaml --scenarios /tmp/impactgraph-example/scenarios
PYTHONPATH=src python benchmarks/propagation.py --sizes 100,300 --runs 3
~~~

## Pull request expectations

- Add focused regression tests for behavioral changes and property tests for general invariants.
- Update the relevant API, configuration, algorithm, and user documentation when semantics change.
- Keep the core independent from the web frontend.
- Preserve deterministic behavior unless a feature explicitly introduces seeded randomness.
- Avoid arbitrary risk scores and unsupported probability claims.
- Keep imported, observed, and inferred dependency provenance explicit.
- Describe breaking schema/API changes and migration requirements clearly.
- Include benchmark environment, graph shape, command, and before/after results for performance claims.
- State the validation commands you ran and identify anything you could not run.

## Code style

Python uses Ruff linting and type hints. The package includes a py.typed marker; mypy is available in the development extra. Frontend code uses TypeScript. Keep modules focused and public APIs documented.

## Security

Treat architecture files, Prometheus snapshots, importer inputs, API requests, and rendered report content as untrusted. Do not execute imported project code. Report suspected vulnerabilities privately according to [SECURITY.md](SECURITY.md); do not publish exploit details in an issue.
