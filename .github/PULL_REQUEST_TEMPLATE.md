## Summary

Describe the problem, user-facing behavior, and why this change belongs in ImpactGraph.

## Model and API semantics

- [ ] State-propagation and dependency-policy behavior is unchanged, or the semantic change is explained.
- [ ] Failure-domain and provenance assumptions are explicit.
- [ ] API/schema compatibility and migration impact are described.
- [ ] No empirical probability, runtime dependency, or production-observation claim is introduced without evidence.

## Verification

- [ ] Added or updated focused regression tests.
- [ ] uv sync --locked --extra web --extra dev succeeds.
- [ ] uv run pytest --cov=impactgraph_resilience --cov-fail-under=85 passes.
- [ ] uv run ruff check src tests passes.
- [ ] uv run python scripts/generate_schemas.py --check passes.
- [ ] uv run pip-audit passes.
- [ ] Frontend checks pass when web files change: npm ci, npm run test, npm run typecheck, npm run build.
- [ ] Updated user, API, algorithm, and configuration documentation where applicable.

## Validation notes

List commands and platforms tested. Identify anything you could not run and why.

## Screenshots or sample output

For user-interface changes, include a real screenshot. For CLI/API changes, include a small sanitized example where useful.
