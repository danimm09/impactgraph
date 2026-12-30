# Security policy

## Supported versions

Security fixes are currently intended for the latest version on the default branch. This project is in alpha; no long-term support guarantees are made.

## Reporting a vulnerability

Please do not publish exploitable vulnerabilities in a public issue. Use GitHub's private vulnerability reporting feature for this repository once enabled by the repository owner. Until then, contact the maintainers through a private channel listed on the GitHub organization profile.

## Security design notes

- YAML is parsed with a `yaml.SafeLoader` subclass that rejects duplicate keys and bounds input size, structure node count, and nesting depth.
- The core does not execute target application code or interact with real infrastructure.
- The API binds to loopback by default. Remote binding is an explicit opt-in requiring `IMPACTGRAPH_API_TOKEN` (at least 32 characters); API data routes require a bearer token.
- In remote mode the interactive API docs and OpenAPI schema are disabled. The built-in token is a service credential, not a complete user identity/session system.
- Never place `IMPACTGRAPH_API_TOKEN` in `VITE_*` variables, frontend source, or any browser bundle. Vite embeds `VITE_*` values into public JavaScript.
- Remote deployments still require TLS, a trusted reverse proxy, network restrictions, and browser session authentication where a browser UI is exposed.
- The API enforces body-size, declared-versus-actual Content-Length, per-read and total body-read time, model-size, and expensive-request concurrency limits; these are defensive ceilings, not guarantees against all denial-of-service conditions.
- Architecture models may reveal internal topology. Do not commit credentials, secrets, customer data, or sensitive production details.
- Report renderers must escape user-controlled content; security regressions should include malicious-input tests.

See [API security notes](docs/api.md) and [threat model](THREAT_MODEL.md).
