# GitHub repository hardening

ImpactGraph's source and CI can be hardened in code, but the settings below are repository-administration controls and must be enabled in GitHub Settings.

## Protect main

In **Settings → Branches → Add branch protection rule** (or the repository's ruleset UI), target main and enable:

- Require a pull request before merging.
- Require the branch to be up to date before merging.
- Require status checks to pass before merging.
- Require all eleven checks from .github/workflows/ci.yml:
  - python (ubuntu-latest, 3.11)
  - python (ubuntu-latest, 3.12)
  - python (ubuntu-latest, 3.13)
  - python (windows-latest, 3.11)
  - python (windows-latest, 3.12)
  - python (windows-latest, 3.13)
  - python (macos-latest, 3.11)
  - python (macos-latest, 3.12)
  - python (macos-latest, 3.13)
  - frontend
  - distribution-install
- Block force pushes and branch deletion.
- Do not allow bypass of the required checks for routine changes.

Because ImpactGraph is currently maintained by one owner, decide deliberately whether to require an independent approving review. A required approval that the only maintainer cannot provide can block every merge; status checks and PR-only changes are the minimum baseline.

## Private vulnerability reporting

In **Settings → Code security and analysis**, enable private vulnerability reporting if available. Then replace the conditional wording in SECURITY.md with the exact private reporting instructions shown by GitHub. Do not ask reporters to disclose exploitable details in public issues.

## Discovery and project presentation

These settings are edited from the repository's **About** panel and **Settings → Social preview**; they are not changed by commits to the source tree.

Suggested repository description:

> Local-first software architecture resilience analysis: model dependencies, simulate failure propagation, analyze failure domains, compare architectures, and enforce resilience contracts.

Suggested topics (use relevant topics, not a keyword dump):

- architecture-resilience
- software-architecture
- resilience-engineering
- dependency-graph
- fault-simulation
- failure-propagation
- failure-domains
- architecture-diff
- distributed-systems
- reliability-engineering
- resilience-testing
- infrastructure-as-code
- kubernetes
- terraform
- docker-compose
- python
- fastapi
- react
- cytoscape
- sarif

Do not use chaos-engineering as a topic: ImpactGraph does not execute real chaos experiments. Do not add a website URL until there is a real hosted documentation site or demo.

For the social preview, upload a branded 1280 × 640 PNG or JPG. Prefer a real workbench screenshot captured from the running application, with the project name and one short value proposition. Do not use a generated mock UI or imply that a hosted demo exists. Keep the image legible at thumbnail size.

## Verification

After applying settings, check that GitHub marks main as protected and that a test PR cannot merge with any required check failing. A green workflow on an unprotected branch does not enforce these controls.
