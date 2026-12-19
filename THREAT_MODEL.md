# Threat model

## Scope

ImpactGraph is a local-first, model-based architecture analysis tool. It parses user-supplied YAML/JSON, constructs an in-memory dependency graph, executes deterministic simulations, renders reports, and optionally exposes a local HTTP API to its web UI.

## Assets

- Architecture files and operational topology.
- Scenario and resilience-policy definitions.
- Simulation traces and generated reports.
- Local API process and files readable by the operating-system user.

## Trust boundaries

1. YAML/JSON files are untrusted input.
2. HTTP requests to the optional API are untrusted input, even on loopback.
3. User-controlled component IDs, names, descriptions, and scenario text may flow into reports and UI labels.
4. Imported topology (future importer support) is not automatically authoritative evidence of runtime dependency.

## Threats and mitigations

| Threat | Mitigation | Residual risk |
|---|---|---|
| YAML object construction | `yaml.SafeLoader` subclass; no arbitrary Python object constructors | Parser implementation vulnerabilities remain possible |
| Duplicate-key ambiguity | Duplicate mapping keys rejected | Aliases and complex valid documents still require bounded parsing |
| Resource exhaustion | File-size, node-count, and nesting-depth limits | A valid graph can still be computationally expensive |
| Cyclic propagation ambiguity | Cyclic graphs detected and refused by the simulator | Cycles are not simulated in this release |
| HTML/diagram injection | Report renderers escape user-controlled strings | Each new renderer must preserve escaping; Mermaid has its own syntax surface |
| Unauthorized API access | Loopback bind by default; remote bind requires explicit opt-in | No authentication, TLS, or rate limiting is built in |
| Sensitive topology disclosure | Local-first operation and no cloud telemetry | Users can still commit or expose sensitive model files themselves |
| Misleading analysis | Explicit assumptions; no invented failure probabilities; unknown placement reported | Incorrect or incomplete source models can still produce misleading conclusions |

## Security guidance for deployments

- Keep the API bound to `127.0.0.1` unless there is a specific deployment need.
- Do not use `--allow-remote` on an untrusted network.
- For remote access, place the API behind authentication, TLS, network access controls, and request-size/time limits.
- Do not place credentials or personal/customer data in model files.
- Treat imported or inferred relationships as hypotheses until reviewed.
- Run the tool with least-privilege filesystem and network permissions.

## Out of scope

ImpactGraph does not connect to production infrastructure, execute chaos experiments, deploy changes, or establish that a modeled architecture is secure or reliable in the real world.
