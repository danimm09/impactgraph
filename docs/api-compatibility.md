# Public API compatibility policy

This policy defines the compatibility contract intended for the first stable
1.x release. Until version 1.0.0 is published, the current package and API are
pre-release software and may still change.

## API versioning

All public HTTP routes are versioned under `/api/v1`. A stable 1.x release
will preserve the request and response contract of those routes for the full
1.x major line.

Backward-compatible changes include:

- New endpoints under the existing version prefix.
- New optional request properties with documented defaults.
- New optional response properties.
- Additional report metadata that does not change existing field meaning.
- Bug fixes that restore documented behavior without changing valid input semantics.

The following changes are breaking and require a new version prefix such as
`/api/v2`:

- Removing or renaming an endpoint, request field, or response field.
- Changing the meaning, unit, or interpretation of an existing field.
- Making an optional request field mandatory.
- Removing an accepted enum value or changing an existing default.
- Changing the semantics of dependency propagation, temporal event ordering,
  state duration accounting, or incomplete-result reporting.

Clients should ignore response properties they do not use and should handle
unknown optional report metadata. Core enums such as component state, fault
target type, dependency mode, and failure policy are intentionally treated as
contractual values; adding a new value will be documented as a migration item
and will not be silently introduced in a patch release.

## Deprecation and migration

When a breaking API change is required:

1. Introduce the new contract under a new URL prefix.
2. Keep the prior stable prefix available for at least 12 months and at least
   two minor releases, whichever period is longer.
3. Publish migration notes and update the generated JSON schemas and examples.
4. Remove the older prefix only in a major release, with the removal called
   out in release notes.

This is a maintenance policy, not an uptime or support SLA. It does not imply
multi-user, hosted, or production infrastructure support.

## Model and schema versions

Architecture, static scenario, policy, and temporal scenario documents each
carry an explicit model version. Version 1 documents remain valid throughout
the API v1 line. Additive optional fields may be introduced without changing
the document version. A change that alters the interpretation of existing
properties requires a new model version and migration path.

The checked-in JSON Schemas under `schemas/` are the normative machine-readable
contracts. Generated schemas must be updated in the same change as the Pydantic
models and verified by `scripts/generate_schemas.py --check`.

## CLI and distribution compatibility

The Python package follows semantic versioning after 1.0.0. Existing CLI
commands, flags, exit-code meanings, and documented output formats are kept
compatible during 1.x, except for security fixes that require rejecting
previously accepted unsafe input. New commands and optional flags may be added
in minor releases.

The separately versioned web workbench archive is built from the same Git tag
as the Python distributions. A release must verify the Python package version,
module version, citation version, and web package version before publication.

## Scope and limitations

The stable contract describes deterministic analysis of user-supplied models.
It does not promise automatic discovery of production dependencies, live
telemetry, execution of chaos experiments, availability forecasts, or
probability estimates. Temporal simulation models discrete fault and recovery
events and dwell time; it is not a continuous performance or queueing model.
