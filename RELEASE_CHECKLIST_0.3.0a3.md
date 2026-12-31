# Release checklist — ImpactGraph Resilience 0.3.0a3

Current candidate: `0.3.0a3` in `pyproject.toml`, `impactgraph_resilience.__version__`, and `CITATION.cff`.

**Release state:** public alpha source repository; no GitHub Release or PyPI publication has been created. The workflow supports a manual, validated GitHub prerelease from `main`.

## Verified on the review branch

- [ ] Current release candidate must pass all 9 Python/OS matrix cells on Ubuntu, Windows, and macOS (Python 3.11–3.13). The last completed PR run passed 8/9; macOS 3.13 was still queued.
- [x] Python tests (116 passed, 87.62% coverage), Ruff, dependency audit, and generated-schema verification passed on the previous validated candidate; the latest commit raises the enforced coverage floor to 85% and must pass again.
- [x] Frontend tests, TypeScript type-check, and production build pass on the review branch head.
- [x] Lazy-load the graph explorer and split Cytoscape; verified production entry chunk is 193.62 kB (58.53 kB gzip), with the graph engine in a separate on-demand chunk.
- [x] Package metadata, module version, and citation metadata are guarded by tests.
- [x] Commit `uv.lock` and run Python CI/release installs with `uv sync --locked`.
- [x] The review branch is based directly on `main` and has no behind commits.

## Required before release

- [x] Review and merge [PR #18](https://github.com/danimm09/impactgraph/pull/18) into `main`; merge commit `c312047b` passed the complete CI workflow.
- [x] Generate and commit `web/package-lock.json` with Node.js 22.24.0 and npm 10.9.9 in a clean GitHub Actions runner; npm created 204 package entries from the committed manifest.
- [x] Run `npm ci`, `npm audit --audit-level=high`, `npm test`, `npm run typecheck`, and `npm run build` from the committed lockfile on the reviewed branch head; all passed in GitHub Actions.
- [ ] Obtain a successful, non-cancelled run for every Python/OS matrix cell, including macOS 3.13.
- [ ] Re-run wheel and source distribution resource checks and isolated smoke tests on the latest candidate commit.
- [ ] Review the GitHub Release notes and ensure the alpha limitations remain explicit.

## Repository governance — required before calling the project fully hardened

- [ ] Protect `main`: require pull requests, prevent force-pushes/deletion, and require the ten CI checks (the nine Python OS/version matrix checks plus `frontend`).
- [ ] Verify/enable GitHub private vulnerability reporting and update `SECURITY.md` with the supported private contact path.
- [ ] Obtain an independent semantics/security review. The CI matrix is not a substitute for review.

## First GitHub alpha release

Only after every release item above is complete and the stabilization PR has been merged:

1. Confirm `pyproject.toml`, `impactgraph_resilience.__version__`, and `CITATION.cff` all say `0.3.0a3`.
2. Open **Actions → Build and publish ImpactGraph release → Run workflow** on `main`, and enter `0.3.0a3` as the version.
3. The workflow re-runs Python tests, lint, dependency audits, schema checks, wheel+sdist verification, isolated install smoke tests, and the locked frontend build. Only after these checks pass does it create tag `v0.3.0a3` and publish a GitHub prerelease with both Python artifacts.
4. Review the GitHub prerelease and attached distributions.

The release workflow requires the committed `uv.lock` and `web/package-lock.json`, uses `uv sync --locked` and `npm ci`, checks Python/npm dependency advisories, and rebuilds both distributions from their committed dependency graphs. ImpactGraph remains an alpha, model-based architecture analysis tool: it does not observe production, execute chaos experiments, or infer real-world failure probabilities.
