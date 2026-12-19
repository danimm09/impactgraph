# Software architecture

## Design goals

1. Keep the simulation engine independent from the CLI, API, and frontend.
2. Make configuration explicit, strict, and bounded.
3. Make static simulation deterministic and order-independent for supported DAG models.
4. Explain every dependency-derived impact and preserve multiple contributing causes.
5. Avoid a mandatory database or hosted service.
6. Make uncertainty and model limitations visible.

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
       DAG simulation engine
        /      |       \
   Graph   Analysis   Contracts
             |
       Architecture diff
             |
       JSON / Markdown / HTML / Mermaid reporters
```

## Python modules

- `models.py`: strict Pydantic models and invariants, including validated hierarchical failure-domain topology.
- `loader.py`: duplicate-key rejecting safe YAML loader with resource limits.
- `importers/docker_compose.py`: conservative Compose importer with provenance evidence; startup ordering is not promoted to a blocking runtime dependency.
- `graph.py`: adjacency, SCC cycle detection, traversal, and topological ordering.
- `simulation.py`: deterministic DAG evaluation, fault injection, and causal event traces.
- `analysis.py`: single-component and failure-domain outage analysis, including inherited parent-domain outages.
- `diff.py`: structural diff and common single-fault resilience comparison, reusing per-fault analysis deltas to avoid duplicate simulation runs.
- `contracts.py`: target-state and aggregate policy assertions.
- `reporters.py`: JSON, Markdown, HTML, and Mermaid output.
- `sarif.py`: SARIF 2.1.0 export for failed resilience contracts.
- `cli.py`: command-line interface.
- `api.py`: loopback-oriented local FastAPI interface.

## API

`impactgraph serve --model PATH` starts a local server. Routes:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Health and version. |
| GET | `/api/v1/architecture` | Current typed architecture. |
| GET | `/api/v1/analysis` | Single-component and failure-domain analysis. |
| GET | `/api/v1/components/{id}` | Component details, consumers, and dependency groups. |
| POST | `/api/v1/simulate` | Strictly validated scenario payload. |
| POST | `/api/v1/diff` | `{ "before": Architecture, "after": Architecture }` comparison. |

The API uses explicit Pydantic request bodies. The CLI refuses non-loopback binds unless `--allow-remote` is explicitly supplied. The API has no authentication; remote use remains the operator's responsibility and is not recommended without a protected network and authentication layer.

## Frontend

The React application uses Cytoscape.js to render the dependency graph. Its data and simulation results come from the API; it does not reimplement propagation rules. The Architecture Diff view accepts a previously exported architecture JSON as its baseline and compares it with the model currently loaded by the API, including changes to failure-domain parents. The graph supports search and type/state filtering; the inspector shows dependencies, consumers, inherited failure-domain memberships, provenance, and evidence.

## Distribution

The Python wheel includes built-in e-commerce examples and JSON schemas through `importlib.resources`. `impactgraph example` copies these resources to a working directory. The frontend is a source application under `web/`; it is not embedded as a prebuilt static site in the Python wheel.

## Future boundaries

Importers must retain provenance and must not silently convert weak signals (such as container startup order) into guaranteed runtime dependencies. Temporal simulation should be a separate engine mode rather than overloading the deterministic static DAG solver.
