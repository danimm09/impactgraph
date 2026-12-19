# Security policy

## Supported versions

Security fixes are currently intended for the latest released version on the default branch. This project is in alpha; no long-term support guarantees are made.

## Reporting a vulnerability

Please do not publish exploitable vulnerabilities in a public issue. Use GitHub's private vulnerability reporting feature for this repository once enabled by the repository owner. Until then, contact the maintainers through a private channel listed on the GitHub organization profile.

## Security design notes

- YAML is parsed with a `yaml.SafeLoader` subclass that rejects duplicate keys and bounds input size, structure node count, and nesting depth.
- The core does not execute target application code or interact with real infrastructure.
- The local API has no authentication, TLS, or rate limiting. The CLI binds to loopback by default and requires `--allow-remote` for non-loopback addresses. That flag does not make remote exposure safe.
- Architecture models may reveal internal topology. Do not commit credentials, secrets, customer data, or sensitive production details.
- Report renderers must escape user-controlled content; security regressions should include malicious-input tests.
- The API should only be exposed behind an authenticated, TLS-terminating reverse proxy with network restrictions and request limits.
