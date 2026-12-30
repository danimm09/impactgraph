<div align="center">

<img src="assets/impactgraph-mark.svg" alt="ImpactGraph mark" width="104" />

# ImpactGraph Resilience

**Model your architecture. Inject a failure. See what breaks — and why.**

A local-first architecture resilience engine for dependency graphs, deterministic failure propagation, failure-domain analysis, architecture comparison, and executable resilience checks.

[![Stars](https://img.shields.io/github/stars/danimm09/impactgraph?style=social)](https://github.com/danimm09/impactgraph/stargazers)
[![Forks](https://img.shields.io/github/forks/danimm09/impactgraph?style=social)](https://github.com/danimm09/impactgraph/network/members)
[![CI](https://img.shields.io/github/actions/workflow/status/danimm09/impactgraph/ci.yml?label=CI)](https://github.com/danimm09/impactgraph/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Pre-release](https://img.shields.io/badge/status-pre--release-orange)

[Quick start](#quick-start) · [Capabilities](#capabilities) · [Workbench](#web-workbench) · [Documentation](#documentation) · [Contributing](#contributing)

</div>

ImpactGraph helps platform engineers, SREs, and software architects reason about system resilience before an outage. Describe components and dependency policies, model failure domains, inject hypothetical faults, inspect causal propagation, compare architecture revisions, and make resilience expectations part of CI.

> **Important scope boundary:** ImpactGraph is a model-based analysis tool, not a production observability or chaos-engineering platform. It does not discover every runtime dependency, connect to or modify infrastructure, run real chaos experiments, or predict empirical failure probabilities. Its conclusions depend on the quality of the model and assumptions you provide.

## See the model, not just a score

ImpactGraph explains how a fault travels through dependencies and which critical capabilities become degraded or unavailable.

~~~mermaid
flowchart LR
  subgraph Payments
    P1[Primary provider]
    P2[Backup provider]
  end
  G[Quorum dependency] --> C[Checkout]
  P1 --> G
  P2 --> G
  C --> K[Purchase capability]
  F[Inject primary outage] -.-> P1
  classDef fault fill:#7f1d1d,color:#fff,stroke:#ef4444
  class F fault
~~~

Use it to answer practical architecture questions:

| Question | ImpactGraph analysis |
|---|---|
| What breaks when a provider fails? | Deterministic state propagation and causal trace |
| Are replicas actually independent? | Hierarchical failure-domain and correlated-outage analysis |
| Did a proposed change make resilience worse? | Architecture diff with regression exit codes |
| Which component combinations disable a critical capability? | Bounded minimal component cut sets |
| Can a resilience requirement be enforced in CI? | Executable policies, scenario checks, and SARIF output |

## Quick start

Requirements: Python 3.11+ and [uv](https://docs.astral.sh/uv/). Node.js 22+ is only needed for the web workbench.

~~~bash
git clone https://github.com/danimm09/impactgraph.git
cd impactgraph
uv sync --locked --extra web

# Create and validate the bundled example architecture
uv run impactgraph example --output impactgraph-example
uv run impactgraph validate impactgraph-example/impactgraph.yaml

# Analyze architecture resilience
uv run impactgraph analyze --model impactgraph-example/impactgraph.yaml

# Simulate a payment-provider outage
uv run impactgraph simulate \
  --model impactgraph-example/impactgraph.yaml \
  --scenario impactgraph-example/scenarios/payment-provider-outage.yaml \
  --format markdown
~~~

For a development environment with tests and tooling, use:

~~~bash
uv sync --locked --extra web --extra dev
uv run pytest
uv run ruff check src tests
~~~

The CLI emits machine-readable JSON without terminal decoration, so reports can be piped into other tools:

~~~bash
uv run impactgraph simulate --model MODEL.yaml --scenario SCENARIO.yaml --format json | jq '.states'
~~~

## Capabilities

### Architecture and failure analysis
- Strict Pydantic models and a bounded YAML loader that rejects duplicate keys.
- Dependency groups with all, any, quorum, and optional semantics.
- Deterministic provider-first simulation with causal event and root-fault traces. Cyclic graphs are rejected for simulation because non-monotone fail-open policies can make their fixed point ambiguous.
- Hierarchical failure domains, inherited parent outages, and correlated quorum analysis.
- Model-quality findings for unplaced critical components, isolated components, and unused failure domains.

### Change safety and resilience testing
- Compare architecture revisions, including components, dependencies, and failure-domain topology.
- Detect modeled resilience regressions and use --fail-on-regression as a CI gate.
- Define executable resilience contracts for target states, availability, and aggregate impact.
- Export SARIF 2.1.0 findings for GitHub code scanning.
- Enumerate bounded, inclusion-minimal component cut sets for critical capabilities. Reports disclose when search budgets make results incomplete.

### Infrastructure import and extensibility
- Import Docker Compose, Kubernetes manifests, and Terraform JSON snapshots.
- Keep uncertain or inferred relationships separate from verified runtime dependencies.
- Produce review reports so engineers can inspect importer assumptions before accepting a model.
- Extend import support through the impactgraph.importers.v1 Python entry-point contract. Executable third-party plugins are trusted code and must be reviewed before installation.

### Time, observations, and estimates
- Run deterministic timelines with component, failure-domain, and dependency-edge fault/recovery events.
- Import user-supplied Prometheus text snapshots with explicit metric mapping, freshness checks, and conflict diagnostics. There is no live scraping or polling.
- Run seeded Monte Carlo estimates using explicit per-component exponential failure/repair assumptions and bounded work budgets. These are conditional estimates, not measured SLOs or empirical forecasts.

### Local web workbench and API
- Explore dependency graphs, highlight paths, inspect failure domains, and navigate large graphs.
- Edit architecture drafts locally; import/export JSON, save scenarios, replay timelines, and compare state durations.
- Use local FastAPI endpoints for analysis, simulation, temporal runs, observations, cut sets, and architecture diffs.
- Apply request-size, model-size, concurrency, and optional remote bearer-token controls.

## Web workbench

The workbench runs locally alongside the API; there is no hosted public demo at this time.

Terminal 1 — create the example and start the API:

~~~bash
uv run impactgraph example --output impactgraph-example
uv run impactgraph serve --model impactgraph-example/impactgraph.yaml
~~~

Terminal 2 — start the frontend:

~~~bash
cd web
npm ci
npm run dev
~~~

Open http://localhost:5173.

The API binds to loopback by default. Remote binding is an explicit opt-in and requires --allow-remote plus an IMPACTGRAPH_API_TOKEN of at least 32 characters. Use TLS and network controls at a trusted reverse proxy. Never put the server token in a VITE_* variable: Vite embeds those values in public browser JavaScript. The browser workbench does not provide user accounts, roles, or multi-user collaboration.

## CLI overview

| Command | Purpose |
|---|---|
| impactgraph init | Generate a starter architecture model |
| impactgraph example | Copy the bundled e-commerce example, policies, scenarios, and schemas |
| impactgraph validate MODEL | Validate architecture structure and report warnings |
| impactgraph analyze --model MODEL | Analyze component and declared failure-domain outages |
| impactgraph simulate --model MODEL --scenario SCENARIO | Run deterministic fault propagation |
| impactgraph diff --before A --after B | Compare architecture revisions and detect regressions |
| impactgraph check --model MODEL --policies FILE --scenarios DIR | Execute resilience contracts |
| impactgraph cut-sets --model MODEL | Search bounded minimal component cut sets |
| impactgraph import-compose FILE | Import a Docker Compose model |
| impactgraph import kubernetes FILE | Import Kubernetes manifests |
| impactgraph import terraform FILE | Import Terraform JSON |
| impactgraph importers | List installed importer plugins |
| impactgraph simulate-timeline --model MODEL SCENARIO | Run a deterministic fault/recovery timeline |
| impactgraph observe-prometheus --model MODEL SNAPSHOT | Review a local Prometheus text snapshot |
| impactgraph simulate-observed --model MODEL SCENARIO --observations REPORT | Replay observed states as a simulation baseline |
| impactgraph monte-carlo --model MODEL REQUEST.json | Estimate availability under explicit assumptions |
| impactgraph serve --model MODEL | Start the local API |

Use --format json, --format markdown, or --format html where supported. Add --output FILE to write a report. See the [CLI and API documentation](docs/api.md) and [configuration guide](docs/configuration.md) for details.

## API

The versioned API currently exposes:

- GET /api/v1/health
- GET /api/v1/architecture
- GET /api/v1/analysis
- GET /api/v1/components/{component_id}
- POST /api/v1/analysis/model
- POST /api/v1/simulate
- POST /api/v1/simulate/model
- POST /api/v1/simulate/temporal
- POST /api/v1/simulate/monte-carlo
- POST /api/v1/observations/prometheus
- POST /api/v1/cut-sets
- POST /api/v1/diff

See the [API reference](docs/api.md) and the [API compatibility policy](docs/api-compatibility.md).

## Accuracy and limitations

ImpactGraph deliberately keeps the boundary between a model and a real system explicit:

- No live production discovery, telemetry scraping, infrastructure mutation, or chaos experiments.
- Infrastructure imports are static and review-oriented. They do not prove runtime dependencies or automatically infer independent failure domains.
- Temporal simulation is discrete and deterministic; it does not model latency, throughput, queueing, retries, circuit breakers, or capacity.
- Monte Carlo uses independent exponential component failure/repair profiles and a fixed sampling interval. Common-cause correlation and empirical calibration are outside the current model.
- Minimal cut sets are bounded to component-level outages, critical capabilities, and configured search budgets. Incomplete results must not be interpreted as a complete inventory.
- Architecture diff is not a full equivalence proof or an exhaustive multi-fault analysis.
- The API bearer token is a service credential, not an internet-facing identity and session system.

Read [algorithm semantics](docs/algorithms.md), the [threat model](THREAT_MODEL.md), and the [1.0 release checklist](RELEASE_CHECKLIST_1.0.0.md) before relying on results in a production decision.

## Documentation

- [Architecture overview](docs/architecture.md)
- [Core concepts](docs/concepts.md)
- [Algorithms and simulation semantics](docs/algorithms.md)
- [Configuration reference](docs/configuration.md)
- [Infrastructure importers and plugin contract](docs/importers.md)
- [Prometheus snapshot observations](docs/observability.md)
- [Reliability estimates and statistical assumptions](docs/reliability.md)
- [API reference](docs/api.md)
- [API compatibility policy](docs/api-compatibility.md)
- [GitHub Actions integration](docs/github-actions.md)
- [Roadmap](ROADMAP.md)
- [Security policy](SECURITY.md)

## Development and quality

~~~bash
uv sync --locked --extra web --extra dev
uv run pytest --cov=impactgraph_resilience --cov-report=term-missing
uv run ruff check src tests
uv run python scripts/generate_schemas.py --check

cd web
npm ci
npm run test
npm run typecheck
npm run build
~~~

CI exercises Python 3.11–3.13 on Ubuntu, Windows, and macOS, plus frontend dependency audit, tests, type checking, production build, and wheel/sdist installation on a separate clean runner. See the live [GitHub Actions runs](https://github.com/danimm09/impactgraph/actions).

## Project status

ImpactGraph is a pre-release project. The proposed 1.0 scope and its remaining quality, security, independent-review, and publication gates are tracked in [RELEASE_CHECKLIST_1.0.0.md](RELEASE_CHECKLIST_1.0.0.md). Do not infer stable-production readiness from the feature list or CI badge alone.

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Please include a minimal reproducer and regression test for behavioral changes, explain expected state transitions, and preserve explicit provenance for imported or inferred topology.

If ImpactGraph is useful to your work, consider starring the repository so other engineers can discover it. Bug reports, thoughtful reviews, and focused contributions are just as valuable.

## License

MIT. See [LICENSE](LICENSE).
