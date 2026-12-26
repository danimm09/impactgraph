# ImpactGraph Resilience 0.3.0a1 — implementation audit

Date: 2026-12-26  
Status: alpha candidate; public GitHub repository was not modified.

## Scope

This update continues the existing ImpactGraph product: deterministic architecture modelling, DAG failure propagation, resilience analysis/contracts, architecture diff, Docker Compose import, local API, and React/Cytoscape workbench. It does not claim production observability, chaos execution, temporal recovery simulation, or failure probabilities.

## Implemented changes

### Python engine and graph algorithms

- Added immutable per-analysis `ArchitectureIndex` maps for components, domains, dependency groups, reverse consumers, providers, and inherited failure-domain memberships.
- Reused that index across critical-dependency closure, graph ordering, and simulation to avoid rebuilding graph indexes in nested analysis loops.
- Changed shortest-path reconstruction to keep parent pointers and reconstruct the path once rather than copying the full path at each BFS step.
- Added regression checks for graph semantics, unsupported cycles, model quality, and bounded analyses.

### Minimal component cut sets

- Added deterministic, inclusion-minimal component-outage enumeration for declared critical capabilities.
- Added independent scenario and candidate-combination budgets. The combination budget includes candidates that are pruned without simulation.
- Results have a stable schema for cyclic models, no-target models, baseline-unavailable capabilities, complete searches, and budget-exhausted searches.
- Partial results are marked `complete: false`; the CLI writes the report and returns exit code 3. No failure probability or likelihood score is fabricated.
- Added CLI, API, and workbench controls for the maximum order and both budgets.

### Docker Compose import

- Preserved service, network, profile, volume, mount, healthcheck, replica, secret, config, and `depends_on` metadata where supported.
- Added review-report output that calls out semantics that are intentionally not inferred.
- Kept `depends_on` as optional/fail-open imported metadata; startup order is not promoted into a proven runtime functional dependency.
- Added validation for malformed top-level metadata maps, service definitions, mount types, and replica counts.

### API and security

- Added body size and read-time limits, architecture shape limits, scenario-fault limits, and bounded concurrent expensive requests.
- Added optional bearer-token protection for explicit remote binding; remote mode requires at least 32 characters and hides interactive docs/OpenAPI.
- Kept the default API loopback-only. Remote deployments still need TLS termination, network restrictions, reverse-proxy/session controls for browser clients, and monitoring.
- Ensured the browser bundle does not receive a `VITE_*` server secret.
- Added frontend request timeouts, caller cancellation, URL encoding, content-type validation, and structured HTTP errors.

### Frontend and workbench

- Reconciled Cytoscape elements by stable ID and retained the graph instance, pan, and zoom across filters/state updates.
- Added explicit dependency-group graph nodes so `all`, `any`, `quorum`, and `optional` relationships are not flattened into indistinguishable edges.
- Made group semantics explain the threshold policy (`fail_closed`, `fail_open`, or `degrade`).
- Selected force-directed, breadth-first, or grid layouts according to graph size.
- Paginated the keyboard-accessible component/group navigator to avoid rendering thousands of buttons at once.
- Added a Minimal Cut Sets workbench page and API integration.

### Tooling, CI, and documentation

- Added Python CI matrix for 3.11–3.13, coverage gate, Ruff, schema verification, dependency audit, and distribution build.
- Added frontend Vitest, typecheck, and Vite build steps for Node 22.
- Added grouped Dependabot updates for Python, npm, and GitHub Actions.
- Added Node version metadata (`web/.nvmrc`, `engines`) and npm strict-engine settings.
- Updated README, algorithm/API/architecture documentation, changelog, threat model, security notes, roadmap, citation metadata, and publishing guidance.
- Updated the build backend requirement and PEP 639 SPDX license metadata.

## Local verification performed

| Check | Result |
|---|---|
| Python test suite | 89 passed |
| Python coverage | 79.26%; CI threshold 75% |
| Python compileall | Passed |
| Generated Pydantic JSON schemas | All three verified current |
| CLI version and cut-set search | Passed |
| Docker Compose example import + review report | Passed (3 services, 2 startup relationships) |
| Benchmark smoke test | 20 and 100 service chains; both identifier orders; 2 runs each |
| TypeScript/TSX syntax transpilation | 9 modules, zero syntax diagnostics |
| Wheel and sdist build | Passed |
| Wheel install target + CLI/resource smoke test | Passed using host-provided dependencies |

## Not verified in this environment

- npm dependencies were not installed because the npm registry was not reachable and no package cache was available. Therefore Vitest, full TypeScript typecheck, and Vite production build were **not** run here. `web/package-lock.json` is intentionally not fabricated; generate and commit it from a network-enabled Node 22 environment before treating frontend installation as fully reproducible.
- Ruff, pip-audit, and mypy were not available locally; their CI steps are configured but have not run against GitHub from this environment.
- Windows and macOS runners were not available.
- GitHub Actions, Dependabot, CodeQL, Pages, and release workflows have not been executed remotely.
- No independent external architecture corpus has been used to claim real-world accuracy.

## Release decision

This is an alpha candidate suitable for review and local use. Do not tag it as a stable release until the frontend lockfile/build/tests, Ruff, dependency audit, and remote CI matrix pass. The public repository and GitHub settings remain unchanged.
