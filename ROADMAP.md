# Roadmap

This roadmap distinguishes shipped functionality from ideas. A roadmap item is not implemented merely because it appears here.

## v0.2 — current alpha

- [x] Typed architecture, scenario, and contract models.
- [x] Duplicate-key rejecting YAML parsing and bounded input size/depth.
- [x] DAG-based, provider-first deterministic propagation.
- [x] Explicit cycle rejection for ambiguous static semantics.
- [x] Causal trace IDs and root-cause links.
- [x] Hierarchical failure-domain entities, inherited ancestor outages, and legacy flat-membership compatibility.
- [x] Single-component and declared-domain outage analysis.
- [x] Aggregate resilience contract assertions.
- [x] Architecture structural diff for components, dependency groups, and failure-domain hierarchy, plus common single-component and domain regression analysis.
- [x] Dependency provenance metadata and evidence requirements.
- [x] Conservative Docker Compose importer with explicit startup-order caveats.
- [x] Reusable GitHub Actions composite action, sample workflow, job summary, failure annotations, and optional SARIF 2.1.0 upload.
- [x] Raw machine-readable CLI output and typed API payloads.
- [x] Architecture Diff view in the web workbench.
- [x] Basic graph search, component-kind filters, state filters, and provenance-aware relationship labels.
- [x] Packaged example and schema resources.
- [x] Regression test suite for audited defects.

## v0.3 — integrations and richer workbench

- [ ] Kubernetes and Terraform importers.
- [ ] Importer SDK and plugin contract.
- [ ] Scenario editor with save/export flow in the web UI.
- [ ] Simulation history (local SQLite).
- [ ] Graph clustering, minimap, path highlighting, and large-graph controls.
- [ ] Runtime observation adapters that can populate `observed` provenance with bounded time-window evidence.

## v0.4 — richer static resilience analysis

- [ ] Dependency-edge failure injection.
- [ ] Minimal cut-set analysis with bounded search and explicit complexity limits.
- [ ] Redundancy and failure-domain hierarchy editor.
- [ ] Explicit capability degradation levels and partial-function semantics.
- [ ] Incremental analysis cache keyed by architecture/scenario hashes.

## v0.5 — temporal simulation

- [ ] Discrete-event simulation for recovery and time-dependent behavior.
- [ ] Latency and timeout propagation.
- [ ] Retry and circuit-breaker behavior.
- [ ] Capacity and queue dynamics.
- [ ] Reproducible Monte Carlo experiments using user-supplied distributions only.

## v1.0 — stability

- [ ] Stable public API and compatibility policy.
- [ ] Complete user/developer documentation.
- [ ] Reproducible published benchmark suite across representative graph shapes.
- [ ] Independent security and semantics review.
- [ ] Built frontend distribution or documented separate frontend package.
- [ ] Release artifacts for supported platforms and package registries.
