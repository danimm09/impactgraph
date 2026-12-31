# Changelog

All notable changes to ImpactGraph Resilience are documented here.

## [Unreleased]

### Added
- Static Kubernetes manifest and Terraform JSON importers with separate human-review reports; uncertain provisioning or selector references are never silently treated as verified runtime dependencies.
- Third-party infrastructure importer entry-point contract with output validation and explicit plugin trust warnings.
- Bounded deterministic temporal fault/recovery simulation for components, failure domains, and individual dependency edges, with exact event-boundary samples and per-component dwell-time accounting.
- Workbench Timeline Lab with multiple fault windows, local scenario save/load, JSON import/export, bounded replay history, and duration comparison.
- Failure-domain hierarchy editor with cycle-safe parent edits, component membership assignment, local architecture drafts, JSON import/export, and draft analysis/simulation.
- Read-only Prometheus text snapshot ingestion through CLI, API, and workbench, including explicit component/metric mapping, freshness/conflict reporting, and observed-state replay.
- Strict observed-state replay command that rejects duplicate JSON keys, unknown components, invalid states, and oversized reports.
- Versioned API v1 compatibility/deprecation policy and stable 1.0 release checklist.
- Seeded Monte Carlo availability estimation in CLI, API, and workbench using bounded exponential failure/repair profiles, per-component distributions, system availability intervals, and explicit assumption warnings.

### Changed
- Draft analysis and simulation reuse bounded LRU caches keyed by canonical architecture content.
- Release workflow distinguishes preview versions from stable versions and attaches a separately versioned web workbench archive.
- Frontend and Python package versions are checked for consistency.
- Pin external GitHub Actions dependencies to immutable commit SHAs in CI, release, the reusable composite action, and maintained examples.
- Verify wheel and source-distribution installation on a separate clean GitHub Actions runner after the Python matrix and frontend checks pass.
- Include the authoritative 1.0 release checklist in the source distribution and exclude superseded alpha-only release documents.
- Require the release workflow's commit to be reachable from main and verify the packaged web archive with SHA-256 checksums.

### Fixed
- Compare baseline states for shared critical capabilities in architecture diffs, surfacing regressions caused by newly added unavailable dependencies before fault scenarios are injected.
- Weight Monte Carlo availability by elapsed time for partial final intervals and apply stochastic state transitions at interval boundaries rather than one sample early.
- Preserve maximal independent root causes in propagation traces, including overlapping equal-severity faults; prevent ineffective or weaker causes from being reported as the reason for a worse state.
- Compare component-level single-point-of-failure summaries only over critical capabilities present in both architectures, so adding or removing a target capability alone cannot masquerade as a resilience change.
- Enforce per-read and total HTTP request-body deadlines, reject duplicate/malformed/mismatched Content-Length headers, and reject excessively nested Terraform JSON snapshots.
- Escape untrusted free-form text in Markdown reports to prevent HTML and heading injection.

### Security
- Bound Prometheus exposition, sample, line, label, mapping, timestamp, request-body, and saved-report sizes.
- Reject malformed UTF-8, non-finite/out-of-range timestamps, ambiguous samples, and duplicate keys in observation JSON files.
- Keep Prometheus ingestion snapshot-only: no scraping, polling, credentials, or infrastructure mutation.
- Enforce per-read and total HTTP body-read deadlines and strict Content-Length checks; bound Terraform JSON nesting and normalize parser recursion failures.
- Escape untrusted free-form values in Markdown reports before rendering.

## [0.3.0a3] - 2026-12-30

### Fixed
- Correct resilience diff semantics: failure-domain outage outcomes are compared only for IDs shared by both architecture versions; one-sided domains are explicitly reported as non-comparable.
- Include descendants in the affected-component list for parent failure-domain outage findings.
- Fix CLI terminal analysis cycle-count rendering and create missing parent directories for Mermaid graph exports.
- Escape all dynamic HTML report state values and restrict CSS state classes to supported values.
- Include `pyproject.toml` in the source distribution manifest and validate its metadata/resources in the sdist.
- Read the displayed web-workbench engine version from the API health response rather than a stale hard-coded version.

### Added
- CLI and API regression coverage for output formats, overwrite protection, cut sets, server safety, bearer-token checks, and request limits.
- Cross-platform CI matrix for Python 3.11–3.13 on Ubuntu, Windows, and macOS, with an 85% coverage floor.
- Release workflow with version/tag validation, Python tests, lint, dependency audits, generated-schema verification, and wheel+sdist content checks.
- Isolated wheel and source-distribution installation smoke tests that run the CLI outside the source tree.
- A release checklist for the current alpha candidate.

### Performance
- Lazy-load the interactive graph view and split Cytoscape into its own vendor chunk. The reviewed production build reduced the main JavaScript entry from 581.11 kB (183.08 kB gzip) to 193.62 kB (58.53 kB gzip); the separate Cytoscape chunk is loaded on demand (379.53 kB, 122.07 kB gzip).
- Keep graph-container dimensions stable and expose an accessible loading status while the graph chunk is fetched.

### Release gate
- Frontend release builds require a committed npm lockfile and use `npm ci`; the release workflow fails closed if the lockfile is missing.

## [0.3.0a1] - 2026-12-26

### Added

- Immutable per-analysis `ArchitectureIndex` for component/domain maps, consumer/provider adjacency, dependency groups, and inherited failure-domain memberships.
- Bounded exact enumeration of inclusion-minimal component outage sets for critical capabilities (`impactgraph cut-sets` and `POST /api/v1/cut-sets`).
- Structural failure-importance signals based on participation in minimal cut sets; no probabilities or risk likelihoods are inferred.
- Model-quality findings for unplaced high/critical components, isolated components, unused domains, and baseline capability status.
- Docker Compose import-review JSON report and metadata tags for volume references, healthcheck presence, and declared replicas.
- API request-size, body-read-time, model-size, expensive-request-concurrency, and injected-fault limits.
- Optional bearer-token protection for remote API binds; remote mode disables interactive docs and the OpenAPI schema.
- Persistent Cytoscape instance, explicit dependency-group nodes, topology-only layout refreshes, filter/search updates without relayout, and accessible component/group navigation.
- Frontend API timeouts, cancellation, structured HTTP errors, response content-type checks, and client contract tests.
- Additional test coverage for minimal cut sets, index reuse, path reconstruction, remote auth, request limits, and import review.

### Changed

- Graph traversal `find_path` reconstructs a path once from parent pointers rather than copying path arrays into the BFS queue.
- Simulation and critical-closure analysis reuse a per-run immutable architecture index.
- API health and package metadata report version `0.3.0a1`.
- Remote bearer credentials are never compiled into Vite browser bundles.
- Dependabot groups compatible minor/patch updates to reduce fragmented update PRs.

### Scope and limitations

- Cut-set search covers component-level `UNAVAILABLE` faults only; failure-domain outages remain separate. Results are exact only within the model, selected maximum order, and scenario budget.
- The frontend lockfile and full browser build must be generated/verified in a network-enabled environment before publishing a release.
- Remote deployment still requires TLS, reverse-proxy authentication/session controls for browser clients, network restrictions, and operational monitoring.

## [0.2.0] - 2026-12-19

### Added

- Provider-first topological simulation for deterministic, order-independent DAG evaluation.
- Explicit rejection of cyclic simulations when the configured policies cannot guarantee a unique fixed point.
- Causal trace event IDs, root fault IDs, and upstream event references.
- SARIF 2.1.0 contract-report export through `impactgraph check --sarif-output`.
- Explicit hierarchical failure-domain entities, parent-outage inheritance, and legacy flat-membership compatibility.
- Exhaustive declared-domain outage simulations, including quorum common-cause failures and unknown-placement findings.
- Architecture Diff Engine, conservative Docker Compose importer, dependency provenance, reusable GitHub Actions composite action, typed API payloads, and packaged example/schema resources.
- Expanded CLI, API, workbench, and regression tests.

### Changed

- Single simulation complexity is linear for acyclic models; repeated full-graph fixed-point scans were removed.
- Cycle documentation now accurately reflects that cycles are detected but not simulated.

### Limitations

- No temporal recovery, retries, circuit-breaker timing, latency, throughput, or capacity simulation.
- No production telemetry ingestion or real chaos execution.
- The frontend is distributed as source and must be built separately.

## [0.1.0] - 2026-12-19

### Added

- Initial typed architecture, scenario, and resilience-policy models.
- YAML loader and JSON Schema exports.
- Dependency groups: `all`, `any`, `quorum`, and `optional`.
- Component and failure-domain fault injection.
- CLI, local API, React/Cytoscape workbench, example architecture, tests, and CI.
