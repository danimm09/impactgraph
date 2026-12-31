# Roadmap

This roadmap separates the proposed 1.0 product scope from release-readiness work and post-1.0 research. A future idea is not implemented merely because it appears here.

## ImpactGraph 1.0 — candidate feature scope

The following capabilities are implemented in the current release-candidate branch. They remain subject to the correctness, security, documentation, and release gates below.

### Architecture model and static resilience analysis

- [x] Strict Pydantic architecture, scenario, and policy models.
- [x] Duplicate-key rejecting safe YAML parsing with bounded input size, structure size, and depth.
- [x] Directed dependency groups with all, any, quorum, and optional semantics.
- [x] Deterministic provider-first DAG propagation, causal traces, root-fault links, and explicit cycle rejection.
- [x] Hierarchical failure domains, inherited parent outages, and correlated quorum analysis.
- [x] Single-component and declared-domain outage analysis, structural findings, and model-quality diagnostics.
- [x] Resilience contracts with component and aggregate assertions, CI exit codes, and SARIF output.
- [x] Architecture diff across components, dependencies, and failure-domain topology, including explicit incomplete-comparison reporting.
- [x] Bounded minimal component cut-set enumeration with inclusion-minimal pruning and incomplete-result semantics.
- [x] Immutable per-analysis graph indexes, optimized path reconstruction, and large-graph benchmark tooling.

### Infrastructure and evidence

- [x] Conservative Docker Compose importer with review output.
- [x] Kubernetes manifest importer with explicit inferred relationships and review output.
- [x] Terraform JSON snapshot importer with provisioning-order metadata; no HCL execution or assumed runtime edges.
- [x] Third-party importer entry-point contract with output validation and executable-plugin trust warnings.
- [x] Dependency provenance for declared, imported, observed, and inferred relationships.

### Timeline, observations, and estimates

- [x] Deterministic discrete-event fault/recovery timelines for components, failure domains, and dependency edges.
- [x] Exact event-boundary sampling, dwell-time accounting, and hard event/sample/state-cell budgets.
- [x] Read-only Prometheus text snapshot ingestion with explicit metric mapping, freshness/conflict handling, and observed-state replay. No live scraping.
- [x] Seeded Monte Carlo estimates using explicit per-component exponential failure/repair profiles, reproducible seeds, and sample/work budgets.
- [x] Explicit documentation of sampling, statistical, and evidence limitations.

### API and workbench

- [x] Versioned /api/v1 surface and documented compatibility/deprecation policy.
- [x] Local FastAPI service with request/model/concurrency bounds and opt-in bearer authentication for remote service use.
- [x] Client-supplied architecture drafts with bounded content-keyed analysis/index caches.
- [x] React/Cytoscape workbench with architecture exploration, failure-domain editing, simulation, timeline lab, local history, import/export, comparison, and graph navigation.
- [x] Frontend timeout, cancellation, structured response validation, and utility tests.
- [x] Reproducible Python and npm lockfiles, generated schemas, example models, and a release workflow for wheel, source distribution, and web archive.

## Remaining 1.0 release gates

These are not new product features. They are required proof and governance before calling the project stable.

Latest verified release-candidate CI evidence: candidate head
`18080dd891f7a18967e9cb845e313ede5fbe3227`, GitHub Actions run
[52962879688](https://github.com/danimm09/impactgraph/actions/runs/52962879688).
All 11 jobs passed: all nine Ubuntu/Windows/macOS × Python 3.11/3.12/3.13
matrix cells, the frontend audit/tests/type-check/build job, and the separate
clean-runner wheel/source-distribution installation job. This evidence is
specific to the candidate head; it is not a substitute for independent semantic
and security reviews, repository governance changes, or final tag/release checks.

- [x] All nine Python OS/version matrix cells pass on candidate head `18080dd891f7a18967e9cb845e313ede5fbe3227`: Ubuntu, Windows, and macOS × Python 3.11, 3.12, and 3.13.
- [x] Frontend audit, tests, type-check, and production build pass on candidate head `18080dd891f7a18967e9cb845e313ede5fbe3227`.
- [x] Python coverage remains at least 85%; Ruff, dependency audit, and generated-schema checks pass on the candidate head.
- [x] Wheel and source distribution pass content verification and isolated installation/CLI smoke tests on a separate clean runner.
- [ ] The web workbench archive is built from the same release candidate and its tests, type-check, and production build pass.
- [ ] Every advertised capability has an end-to-end example and documented assumptions.
- [ ] An independent reviewer checks propagation semantics, failure-domain correlation, temporal ordering, importer assumptions, cut-set completeness, and Monte Carlo interpretation.
- [ ] An independent security review covers YAML/import parsers, API boundaries, report rendering, and executable plugin trust.
- [ ] Protect main with required checks and PR-only updates; block force pushes and branch deletion.
- [ ] Enable private vulnerability reporting and update SECURITY.md with the exact reporting path.
- [ ] Complete a clean installation from the proposed tag on a separate machine.
- [ ] Align Python, web, and citation versions/classifiers to stable 1.0.0 only after the above gates pass.
- [ ] Run the stable release workflow from main and inspect the tag, release notes, wheel, sdist, and web archive.

The authoritative, commit-specific gate is [RELEASE_CHECKLIST_1.0.0.md](RELEASE_CHECKLIST_1.0.0.md). Do not publish 1.0.0 while any required item remains unchecked.

## Post-1.0 research backlog

These ideas are intentionally outside the 1.0 contract. They should be designed and delivered as separately scoped work after the first stable release, rather than delaying 1.0 indefinitely.

### Incremental architecture analysis

- [ ] Incremental or partial graph recomputation keyed by architecture and scenario deltas. Current caches reuse complete analyses and indexes; they do not recompute changed subgraphs.

### Live telemetry and evidence

- [ ] Live Prometheus scraping/polling with authentication, secure secret storage, retry/backoff, rate limits, tenancy isolation, and lifecycle management.
- [ ] Multi-snapshot time-window evidence and temporal comparison of observations.
- [ ] Prometheus histograms/summaries, SLI/SLO calculations, latency distributions, throughput, saturation, and alert-rule evaluation.
- [ ] Additional telemetry providers and a reviewed observation-adapter plugin contract.

### Operational and performance simulation

- [ ] Extend temporal simulation with retry and circuit-breaker policies.
- [ ] Model latency, throughput, workload arrival, capacity, bounded queues, and recovery timing.

### Empirical and correlated reliability

- [ ] Common-cause and failure-domain-correlated reliability distributions.
- [ ] Empirical calibration and validation against observed production histories.
- [ ] Alternative failure and repair distributions beyond independent exponential per-component profiles.

## Historical implementation milestones

- **v0.3 alpha:** static dependency modeling, deterministic propagation, resilience contracts, diff analysis, failure-domain analysis, cut sets, model-quality findings, API, and initial workbench.
- **v0.4 foundations:** conservative infrastructure import, importer extensibility, and related review/provenance contracts.
- **1.0 candidate:** temporal analysis, expanded workbench, Prometheus snapshot evidence, Monte Carlo estimates, API compatibility policy, and release hardening.

ImpactGraph 1.0 is a local-first, model-based architecture resilience tool. It does not claim to observe live production, discover every runtime edge, execute chaos experiments, or predict empirical failure probabilities.
