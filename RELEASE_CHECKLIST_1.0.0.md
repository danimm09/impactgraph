# Release checklist — ImpactGraph Resilience 1.0.0

**Status: not release-ready.** This checklist is the gate for removing all
alpha/pre-release labels. Do not tag or publish 1.0.0 until every required
item is verified on the exact commit proposed for release.

## Product scope to freeze for 1.0

- [x] Typed architecture, scenario, and policy model with strict bounded parsing.
- [x] Deterministic static propagation, causal traces, resilience contracts,
      architecture diff, declared failure-domain analysis, and cut-set search.
- [x] Docker Compose, Kubernetes manifest, and Terraform JSON importers with
      review reports and explicit provenance.
- [x] Third-party importer entry-point contract with plugin trust warnings.
- [x] Temporal failure/recovery engine with edge outages, exact event boundaries,
      dwell-time accounting, and hard resource budgets.
- [x] React/Cytoscape workbench with architecture explorer, failure-domain
      editor, timeline lab, local history, import/export, comparison, and
      graph navigation.
- [x] Local API routes for server architecture and client-supplied drafts.
- [x] Prometheus text snapshot import, explicit metric/state mapping, local workbench review, and observed-state CLI/API simulation baselines; no live scraping.
- [x] Bounded, seeded Monte Carlo availability estimation in CLI, API, and workbench, driven by explicit exponential failure/repair profiles with sample/work budgets and documented statistical limitations.
- [x] Generated schemas, CLI, wheel/sdist, and versioned web archive in release pipeline.
- [ ] Confirm every advertised capability is documented and independently smoke-tested.

## Correctness, security, and quality gates

Latest verified pre-release CI evidence: commit `53f44266949719ff159065252dd19ac5b4846f22`, GitHub Actions run [52950145744](https://github.com/danimm09/impactgraph/actions/runs/52950145744), with all 11 jobs successful (9 Python OS/version cells, frontend, and clean-runner distribution installation). This is CI evidence for that exact commit, not a substitute for the independent review or final tagged-release checks.

- [x] All 9 Python OS/version matrix cells pass: Ubuntu, Windows, macOS ×
      Python 3.11, 3.12, and 3.13.
- [x] Frontend audit, tests, type-check, and production build pass.
- [x] Python coverage remains at least 85%; Ruff, pip-audit, and generated-schema
      checks pass on the verified pre-release commit.
- [x] Wheel and source distribution pass content verification and isolated
      installation/CLI smoke tests on a separate clean runner.
- [ ] Web workbench archive is built from the same tag and passes import, tests,
      type-check, and production build.
- [x] Release workflow requires the tagged commit to be reachable from `main`, validates the workbench archive contents, and attaches SHA-256 checksums for all distributions.
- [ ] A reviewer who did not implement the core engine reviews propagation
      semantics, domain correlation, edge faults, temporal ordering, incomplete
      cut-set results, and Monte Carlo transition/sampling/confidence-interval
      assumptions and reproducibility.
- [x] Pin every external GitHub Actions dependency in CI, release, the reusable composite action, and maintained examples to a full commit SHA; keep pins maintained through Dependabot.
- [ ] Protect `main` with required PR reviews/checks; disable force pushes and
      deletion. PR-only changes, one approval, stale-review dismissal, latest-push
      approval, conversation resolution, deletion blocking, and non-fast-forward
      blocking are active in the repository ruleset; the eleven required CI checks
      still need to be added to that ruleset.
- [ ] Enable GitHub private vulnerability reporting and verify the private
      reporting path in `SECURITY.md`.
- [ ] Run a clean installation from the proposed tag on a separate machine.

## Version and publication gates

- [ ] Set Python package and module version to `1.0.0`.
- [ ] Set web package version to `1.0.0` and regenerate `web/package-lock.json`.
- [ ] Set `CITATION.cff` version to `1.0.0`.
- [ ] Update classifiers and documentation to stable status; remove stale
      `Alpha`, `alpha`, `aN`, and preview wording that describes the product
      version rather than a historical release.
- [ ] Confirm release workflow publishes a stable GitHub Release (not a prerelease)
      and attaches wheel, source distribution, and web workbench archive.
- [ ] Run the release workflow from `main` for exactly the commit verified above.
- [ ] Inspect the final GitHub Release, tag, notes, and all attached artifacts.

## Explicit non-goals of the 1.0 contract

ImpactGraph 1.0 is a local-first, model-based architecture resilience tool.
It does not claim to observe live production, discover every runtime edge,
execute chaos experiments, or predict real-world failure probabilities.
Temporal timelines are discrete and deterministic. The included Monte Carlo
mode is limited to independent exponential per-component failure/repair
profiles at a fixed sample interval; empirical calibration, common-cause and
failure-domain-correlated distributions, and validation against production
histories remain future work. Retries, circuit-breaker behavior, latency,
throughput, queueing, and capacity also remain outside the 1.0 contract.

The project must not claim to be stable merely by changing a badge, package
version, or release title. The quality, governance, and independent-review
gates above must pass first.
