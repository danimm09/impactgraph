# Software architecture

## Design goals

1. Keep the simulation engine independent from the CLI, API, and frontend.
2. Make configuration explicit, strict, and bounded.
3. Make static simulation deterministic and order-independent for supported DAG models.
4. Explain every dependency-derived impact and preserve multiple contributing causes.
5. Avoid a mandatory database or hosted service.
6. Make uncertainty and model limitations visible.
7. Build reusable immutable per-run indexes rather than repeatedly reconstructing graph maps.

## Layers

```text
CLI ─────────┐                     React / Cytoscape
             │                            │
             ├──────── FastAPI local API ──┘
             │
       Pydantic domain models
             │
       YAML / JSON loaders
             │
       ArchitectureIndex
             │
       DAG simulation engine
        /      |       \
   Graph   Analysis   Contracts
             |          |
       Cut-set search   Architecture diff
             |
       JSON / Markdown / HTML / Mermaid / SARIF reporters
```

## Python modules

- `models.py`: strict Pydantic models and invariants, including validated hierarchical failure-domain topology.
- `loader.py`: duplicate-key rejecting safe YAML loader with resource limits.
- `indexing.py`: immutable per-analysis indexes for components, failure domains, dependency groups, reverse adjacency, and inherited failure-domain memberships.
- `importers/docker_compose.py`: conservative Compose importer with provenance evidence; startup ordering is not promoted to a blocking runtime dependency. `inspect_docker_compose` also emits an import-review report for features that require human modeling.
- `graph.py`: adjacency, SCC cycle detection, traversal, shortest-path reconstruction, and topological ordering.
- `simulation.py`: deterministic DAG evaluation, fault injection, and causal event traces; a `SimulationEngine` reuses a single `ArchitectureIndex`.
- `analysis.py`: single-component and failure-domain outage analysis, model-quality findings, and explicit analysis budgets.
- `cut_sets.py`: bounded exact enumeration of inclusion-minimal component-outage sets for critical capabilities; reports incomplete searches explicitly.
- `diff.py`: structural diff and common single-fault resilience comparison.
- `contracts.py`: target-state and aggregate policy assertions.
- `reporters.py`: JSON, Markdown, HTML, and Mermaid output.
- `sarif.py`: SARIF 2.1.0 export for failed resilience contracts.
- `cli.py`: command-line interface.
- `api.py`: loopback-first FastAPI interface with request-size, model-size, concurrency, and optional bearer-token controls.

## API

`impactgraph serve --model PATH` starts a loopback server. Routes:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Health and version. |
| GET | `/api/v1/architecture` | Current architecture. |
| GET | `/api/v1/analysis` | Single-component and failure-domain analysis. |
| GET | `/api/v1/components/{id}` | Component details and consumers. |
| POST | `/api/v1/simulate` | Strictly validated scenario. |
| POST | `/api/v1/diff` | `{ "before": Architecture, "after": Architecture }` comparison. |
| POST | `/api/v1/cut-sets` | Bounded minimal component cut-set analysis. |

The API defaults to loopback. `--allow-remote` requires `IMPACTGRAPH_API_TOKEN`; when enabled, data routes require a bearer token and interactive docs/OpenAPI are disabled. The token must remain server-side. The browser frontend does not accept a compiled `VITE_API_TOKEN`, because Vite would publish it in the JavaScript bundle. See [API security and limits](api.md).

## Frontend

The React application uses a persistent Cytoscape instance. Topology changes reconcile nodes and edges by stable IDs; search and state/type filters update visibility without recreating the graph or rerunning the layout. Dependency groups are explicit graph nodes so `all`, `any`, `quorum`, and `optional` relationships are not flattened into indistinguishable edges. A keyboard-accessible navigator provides component and dependency-group selection outside the canvas. API requests have timeouts, caller cancellation, structured error handling, and response content-type checks.

## Distribution

The Python wheel includes built-in e-commerce examples and JSON schemas through `importlib.resources`. `impactgraph example` copies these resources to a working directory. The frontend is a source application under `web/`; it is not embedded as a prebuilt site in the Python wheel.

## Future boundaries

Importers must retain provenance and must not silently convert weak signals (such as container startup order) into guaranteed runtime dependencies. Temporal simulation should be a separate engine mode rather than overloading the deterministic static DAG solver.
