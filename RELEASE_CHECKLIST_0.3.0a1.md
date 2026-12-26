# Release checklist — ImpactGraph 0.3.0a1

- [x] Python test suite passes (89 tests).
- [x] Python coverage is above the 75% CI gate (79.26%).
- [x] Generated JSON schemas match Pydantic models.
- [x] CLI cut-set search and Docker Compose import smoke tests pass.
- [x] Wheel and source distribution build successfully.
- [x] Installed-wheel smoke test can report version, copy packaged example resources, validate the example, and run cut-set analysis.
- [x] TypeScript/TSX source syntax transpilation succeeds.
- [ ] Generate and commit `web/package-lock.json` in a network-enabled Node 22 environment.
- [ ] Run `npm ci`, `npm test`, `npm run typecheck`, and `npm run build`.
- [ ] Run Ruff and `pip-audit` in CI.
- [ ] Confirm GitHub Actions on a pull request and push.
- [ ] Check the Python matrix on Linux/Windows/macOS if those systems are claimed as release-supported.
- [ ] Review Dependabot and security workflow configuration in the public repository.
- [ ] Publish a tagged release only after all required checks pass.

No release has been published by this working copy.
