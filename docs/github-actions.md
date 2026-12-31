# GitHub Actions integration

ImpactGraph can run resilience contracts on every pull request. The repository includes a composite action at `.github/actions/resilience-check` that installs ImpactGraph from the same immutable ref used to load the action (unless explicitly overridden), runs the contracts, writes a job summary, emits inline error annotations for failed policies, and creates a SARIF 2.1.0 report.

## Reusable composite action

```yaml
name: Architecture resilience

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  security-events: write # only required when upload-sarif is true

jobs:
  resilience:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
      - name: Check architecture resilience
        uses: danimm09/impactgraph/.github/actions/resilience-check@f94a09968ff59a8c3462a592c37d0bdc407f3a71
        with:
          architecture: architecture/impactgraph.yaml
          policies: architecture/resilience.yaml
          scenarios: architecture/scenarios
          impactgraph-ref: f94a09968ff59a8c3462a592c37d0bdc407f3a71
          upload-sarif: true
```

Set `upload-sarif: false` (the default) when code-scanning permissions are unavailable; the job summary and annotations are still generated. The current repository has no published stable release tag yet, so this example uses the immutable candidate commit `f94a09968ff59a8c3462a592c37d0bdc407f3a71` for both the composite action and the CLI install. When a stable release is published, use its immutable commit SHA (or a protected release tag) consistently for both refs. Do not use a floating branch such as `main` in a production workflow. The API does not send architecture data to a hosted ImpactGraph service.

## Direct CLI usage

```yaml
- name: Install ImpactGraph
  run: python -m pip install "git+https://github.com/danimm09/impactgraph.git@f94a09968ff59a8c3462a592c37d0bdc407f3a71"

- name: Run resilience contracts
  run: >-
    impactgraph check
    --model architecture/impactgraph.yaml
    --policies architecture/resilience.yaml
    --scenarios architecture/scenarios
    --output impactgraph-contracts.json
    --sarif-output impactgraph.sarif

- name: Upload SARIF
  if: always()
  uses: github/codeql-action/upload-sarif@107d1bed955603d0450c957e04541fd3660ec063 # v3
  with:
    sarif_file: impactgraph.sarif
    category: impactgraph-resilience
```

`impactgraph check` exits with `0` when all contracts pass, `1` when at least one contract fails, and `2` for configuration or execution errors. The SARIF file contains failed policy/scenario pairs; passing contracts are retained in the JSON report and Actions summary.

## Required repository structure

The example assumes these files exist in the consuming repository:

```text
architecture/
├── impactgraph.yaml
├── resilience.yaml
└── scenarios/
    ├── payment-provider-outage.yaml
    └── region-outage.yaml
```

Each policy references scenario IDs declared in those YAML files, not their filenames. See [configuration reference](configuration.md).
