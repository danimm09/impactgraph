# Roadmap

This roadmap distinguishes shipped functionality from ideas. A roadmap item is not implemented merely because it appears here.

## v0.3 — static analysis and workbench improvements (alpha)

- [x] Typed architecture, scenario, and resilience-policy models.
- [x] Duplicate-key rejecting YAML parsing and bounded input size/depth.
- [x] DAG-based, provider-first deterministic propagation and explicit cycle rejection.
- [x] Causal trace IDs and root-cause links.
- [x] Hierarchical failure-domain entities and inherited ancestor outages.
- [x] Single-component and declared-domain outage analysis.
- [x] Aggregate resilience contract assertions and architecture diff.
- [x] Dependency provenance metadata and evidence requirements.
- [x] Conservative Docker Compose importer with human-readable review report.
- [x] Immutable per-analysis graph indexes and optimized BFS path reconstruction.
- [x] Bounded minimal component cut-set enumeration with inclusion-minimal pruning and explicit incomplete-result semantics.
- [x] Structural failure-importance signals without probability claims.
- [x] Model-quality findings for unplaced critical components, isolated components, and unused domains.
- [x] API request/model/concurrency bounds and optional bearer-token protection for remote data routes.
- [x] Persistent Cytoscape graph, explicit dependency-group nodes, filter updates without relayout, and accessible graph navigator.
- [x] Frontend API timeout/cancellation/error handling and utility tests.
- [x] Package examples, generated JSON schemas, reusable GitHub Actions integration, and regression tests.

## v0.4 — infrastructure import foundations

- [x] Conservative Kubernetes manifest importer for workloads, Services, and Ingress resources, with explicit inferred relationships and review output.
- [x] Terraform JSON snapshot importer with nested-module traversal, managed-resource mapping, and provisioning-order review metadata; no HCL execution or runtime-edge assumptions.
- [x] Third-party importer entry-point contract with validation of plugin outputs and explicit trust warnings.

## Remaining v1.0 scope and later extensions

- [x] Timeline scenario editor with multiple fault windows, local save/load, JSON import/export, and bounded local run history.
- [x] Comparison of saved timeline runs with per-component state-duration deltas and architecture-snapshot compatibility checks.
- [x] Graph clustering by component kind, shortest declared-path highlighting, minimap navigation, accessible paginated navigator, and bounded large-graph layout selection.
- [x] Failure-domain hierarchy editor with parent-cycle protection, component membership assignment, local draft persistence, JSON import/export, and draft analysis/simulation API endpoints.
- [x] Bounded eight-entry LRU caches for draft analysis results and simulation-engine indexes, keyed by canonical serialized architecture content.
- [ ] Incremental/partial graph recomputation keyed by architecture and scenario deltas (current caches reuse complete results/indexes; they do not recompute changed subgraphs).
- [x] Read-only Prometheus text snapshot adapter with explicit metric/label mapping, freshness/conflict handling, and observed-state simulation baselines.
- [ ] Live metric scraping/stream adapters and multi-snapshot time-window evidence (the current adapter never connects to or polls a Prometheus server).
- [x] Bounded deterministic discrete-event fault/recovery timeline with dependency-edge injection, event-boundary sampling, and exact state dwell-time accounting.
- [ ] Extend the temporal engine with retry and circuit-breaker policies, latency/throughput/capacity models, and queue dynamics.
- [x] Reproducible, seeded user-supplied Monte Carlo availability estimates with bounded exponential failure/repair profiles, system and component distributions, and explicit assumption warnings; no universal or observed failure probabilities are claimed.
- [x] Versioned /api/v1 routes and a documented compatibility/deprecation policy for the 1.x line; final stable behavior remains gated on cross-platform and independent review.
- [ ] Complete cross-platform CI validation on Ubuntu, Windows, and macOS with Python 3.11–3.13 on the final release candidate; an independent semantics/security review also remains required for v1.0.
- [x] Reproducible frontend lockfile and locked CI installation.
- [x] Release workflow builds and attaches a separately versioned web workbench archive alongside the Python wheel and source distribution; actual 1.0 publication remains gated below.


## Observability roadmap

- [x] Conservative read-only Prometheus text snapshot parser with bounded input, explicit metric/state mapping, freshness checks, and stale/future/conflict/unsupported/unmapped reporting.
- [x] Feed validated observed component states into client-supplied what-if simulations with explicit observed-baseline trace roots.
- [ ] Live Prometheus scraping/polling with authentication, secure secret storage, retry/backoff, rate limits, tenancy isolation, and lifecycle management.
- [ ] Prometheus query support for histograms, summaries, SLI/SLO calculations, latency distributions, throughput, saturation, and alert-rule evaluation.
- [ ] Additional telemetry providers and a reviewed observation-adapter plugin contract.


## Reliability analysis roadmap

- [x] Reproducible seeded Monte Carlo availability estimation with per-component exponential failure/repair profiles, bounded sample steps and component-sample work, dependency propagation, system availability and per-component distributions.
- [ ] Discrete-event operational performance simulation for workload arrival, latency, throughput, capacity, bounded queues, retries, circuit breakers and recovery timing.
- [ ] Empirical and correlated reliability distributions, common-cause/failure-domain correlation, and validated calibration against observed production histories.
