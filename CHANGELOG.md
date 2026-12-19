# Changelog

All notable changes to ImpactGraph Resilience are documented here.

## [0.2.0] - 2026-12-19

### Added

- Provider-first topological simulation for deterministic, order-independent DAG evaluation.
- Explicit rejection of cyclic simulations when the configured policies cannot guarantee a unique fixed point.
- Causal trace event IDs, root fault IDs, and upstream event references.
- SARIF 2.1.0 contract-report export through `impactgraph check --sarif-output`.
- Explicit hierarchical failure-domain entities (provider → region → zone → cluster/host), parent-outage inheritance, and legacy flat-membership compatibility.
- Exhaustive declared-domain outage simulations, including quorum common-cause failures and unknown-placement findings.
- Architecture Diff Engine and `impactgraph diff` CLI command, including structural failure-domain hierarchy changes, common single-component/domain resilience regression checks, and `--fail-on-regression` for CI.
- Conservative Docker Compose importer that retains `depends_on` semantics as optional/fail-open imported metadata.
- Dependency provenance and evidence fields with review findings for non-declared relationships.
- Reusable GitHub Actions composite action with job summary, inline failure annotations, optional SARIF 2.1.0 upload, and workflow examples.
- Aggregate resilience contract assertions for healthy/available components and affected/unavailable component budgets.
- Duplicate-key rejecting YAML loader with file-size, object-count, depth, and recursive-alias limits.
- Raw, unwrapped JSON stdout for machine-readable CLI output.
- Explicit remote-bind opt-in for the local API.
- Typed API payload validation and `/api/v1/diff` endpoint.
- Architecture Diff workbench view.
- Packaged example models and JSON schemas, available through `impactgraph example`.
- Regression tests for fail-open order dependence, cycles, domain quorums, YAML duplicates, CLI JSON, contracts, architecture diff, and domain-outage regressions.
- Canonical normalization for provider IDs, failure-domain labels, and component tags to avoid semantic diffs caused only by list ordering.
- Expanded CLI and API validation; cached immutable architecture analysis per local API instance.
- Provenance-aware workbench inspector, causal trace references, component-kind node shapes, and failure-domain diff visualization.

### Changed

- Version bumped to 0.2.0 Alpha.
- Single simulation complexity is linear for acyclic models; repeated full-graph fixed-point scans were removed.
- Cycle documentation now accurately reflects that cycles are detected but not simulated.
- Contract result fields from v0.1 are retained for single-target consumers.

### Limitations

- No temporal recovery, retries, circuit-breaker timing, latency, throughput, or capacity simulation.
- No production telemetry ingestion or real chaos execution.
- Docker Compose import is intentionally partial: services, networks, profiles, and `depends_on` only; Kubernetes and Terraform are not imported.
- Architecture diff compares common single-component and declared failure-domain outage outcomes, not arbitrary failure combinations.
- The frontend is distributed as source and must be built separately.
- Docker Compose import handles services, networks, profiles, and `depends_on`; it is not a full Compose spec implementation.

## [0.1.0] - 2026-12-19

### Added

- Initial typed architecture, scenario, and resilience-policy models.
- YAML loader and JSON Schema exports.
- Dependency groups: `all`, `any`, `quorum`, and `optional`.
- Component and failure-domain fault injection.
- CLI, local API, React/Cytoscape workbench, example architecture, tests, and CI.
