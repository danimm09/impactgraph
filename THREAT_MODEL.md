# Threat model

## Scope

ImpactGraph is a local-first, model-based architecture analysis tool. It parses user-supplied YAML/JSON, constructs an in-memory dependency graph, executes deterministic simulations, renders reports, and optionally exposes an HTTP API to its web UI.

## Assets

- Architecture files and operational topology.
- Scenario and resilience-policy definitions.
- Simulation traces and generated reports.
- Local API process, bearer token (when remote mode is enabled), and files readable by the operating-system user.

## Trust boundaries

1. YAML/JSON files are untrusted input.
2. HTTP requests to the API are untrusted input, including loopback requests.
3. User-controlled component IDs, names, descriptions, evidence, and scenario text may flow into reports and UI labels.
4. Imported topology is not automatically authoritative evidence of runtime dependency.
5. Prometheus exposition snapshots are untrusted user input; metrics and labels may be malformed, stale, conflicting, or refer to components outside the submitted model.
6. Browser JavaScript is public: any value compiled into the Vite bundle must be treated as disclosed to every browser user.

## Threats and mitigations

| Threat | Mitigation | Residual risk |
|---|---|---|
| YAML object construction | `yaml.SafeLoader` subclass; no arbitrary Python object constructors | Parser implementation vulnerabilities remain possible |
| Duplicate-key ambiguity | Duplicate mapping keys rejected | Aliases and complex valid documents still require bounded parsing |
| Resource exhaustion | File/body/model limits, bounded Prometheus sample/line/label counts, per-read and total body-read deadlines, strict Content-Length checks, expensive-request concurrency limit, cut-set scenario budget | Valid high-complexity graphs may still be computationally expensive |
| Cyclic propagation ambiguity | Cyclic graphs detected and refused by simulation and cut-set search | Cycles are not simulated in this release |
| HTML/diagram injection | Report renderers escape user-controlled strings | Each new renderer must preserve escaping; Mermaid has its own syntax surface |
| Unauthorized remote API access | Loopback by default; `--allow-remote` requires a server-side bearer token for data routes | Token is a shared service credential; it is not user identity, and TLS/network controls remain external |
| Browser token disclosure | Frontend deliberately does not read or compile `VITE_API_TOKEN` | A reverse proxy/session is still required for authenticated remote browser access |
| Sensitive topology disclosure | Local-first operation and no cloud telemetry; remote API auth and docs disabled | Users can still commit or expose sensitive model files themselves |
| Misleading analysis | Explicit assumptions, no invented probabilities, unknown placement reported, stale/conflicting observation samples are not applied, cut-set budgets mark partial results incomplete | Incorrect or incomplete source models and incorrect metric mappings can still produce misleading conclusions |

## Security guidance for deployments

- Keep the API bound to `127.0.0.1` unless there is a specific deployment need.
- For remote service clients, set a high-entropy `IMPACTGRAPH_API_TOKEN` only in the server environment and use `--allow-remote`.
- Terminate TLS at a trusted reverse proxy and add network access controls, rate limiting, and monitoring.
- Never put a server token in a `VITE_*` variable, frontend JavaScript, or static hosting configuration. For browser access, use a same-origin authenticated reverse proxy/session.
- Do not place credentials or personal/customer data in model files.
- Treat imported or inferred relationships as hypotheses until reviewed.
- Run the tool with least-privilege filesystem and network permissions.

## Out of scope

ImpactGraph does not connect to production infrastructure, execute chaos experiments, deploy changes, or establish that a modeled architecture is secure or reliable in the real world.
