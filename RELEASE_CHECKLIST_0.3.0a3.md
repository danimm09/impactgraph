# Release checklist — ImpactGraph Resilience 0.3.0a3

Current candidate: `0.3.0a3` in both `pyproject.toml` and `impactgraph_resilience.__version__`.

**Release state:** public source repository; no GitHub Release or PyPI publication has been created.

## Verified on the review branch

- [x] Python CI passes on Python 3.11, 3.12, and 3.13.
- [x] Python coverage gate, Ruff, dependency audit, and generated-schema verification pass.
- [x] Frontend tests, TypeScript type-check, and production build pass on the review branch.
- [x] Lazy-load the graph explorer and split Cytoscape; verified production entry chunk is 193.62 kB (58.53 kB gzip), with the graph engine in a separate on-demand chunk.
- [x] Package metadata and module version match; CI enforces this invariant.
- [x] Commit `uv.lock` and run Python CI/release installs with `uv sync --locked`.
- [x] The review branch is based directly on `main` and has no behind commits.

## Required before release

- [x] Review and merge [PR #18](https://github.com/danimm09/impactgraph/pull/18) into `main`; merge commit `c312047b` passed the complete CI workflow.
- [x] Generate and commit `web/package-lock.json` with Node.js 22.24.0 and npm 10.9.9 in a clean GitHub Actions runner; npm created 204 package entries from the committed manifest.
- [x] Run `npm ci`, `npm audit --audit-level=high`, `npm test`, `npm run typecheck`, and `npm run build` from the committed lockfile on the reviewed branch head; all passed in GitHub Actions.
- [x] Confirm the reviewed release-candidate commit passes the complete Python 3.11–3.13 matrix and frontend CI workflow.
- [ ] Review the built wheel and source distribution; confirm packaged examples and all JSON schemas are present.
- [ ] Review the GitHub Release notes and ensure the alpha limitations remain explicit.

## First GitHub alpha release

Only after every required item above is complete:

1. Confirm `pyproject.toml` and `impactgraph_resilience.__version__` both say `0.3.0a3`.
2. Create and push the annotated tag `v0.3.0a3`.
3. Let `.github/workflows/release.yml` run the test suite, dependency audit, schema check, wheel smoke test, locked frontend build, and resource verification.
4. Review the GitHub prerelease and attached Python distributions.

The release workflow requires the committed `uv.lock` and `web/package-lock.json`, uses `uv sync --locked` and `npm ci`, checks Python/npm dependency advisories, and rebuilds both distributions from their committed dependency graphs. ImpactGraph remains an alpha, model-based architecture analysis tool: it does not observe production, execute chaos experiments, or infer real-world failure probabilities.
