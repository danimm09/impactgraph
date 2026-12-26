# GitHub Actions integration

Copy `impactgraph-resilience.yml` into `.github/workflows/` and change the three input paths to match your architecture model, policy file, and scenario directory. The referenced `v0.3.0a1` tag must exist in the ImpactGraph repository before the workflow can install it; create the release tag after publishing the repository.

The composite action installs ImpactGraph from the selected Git ref, runs `impactgraph check`, appends a pass/fail table to the GitHub Actions step summary, and returns a failing exit code when any contract fails.

The check is model-based. It does not run chaos experiments or inspect deployed infrastructure. Keep model files free of credentials and sensitive topology.
