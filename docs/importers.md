# Infrastructure importers

ImpactGraph importers are static, read-only adapters. They turn an infrastructure
description into an initial architecture model and a separate review report.
They do not apply changes, contact infrastructure APIs, or claim that a
configuration edge is a runtime availability dependency.

## Built-in importers

### Docker Compose

Use the existing Compose importer:

    impactgraph import-compose compose.yaml --output architecture.yaml --review-output review.json

The legacy command remains supported.

### Kubernetes manifests

Use one or more Kubernetes YAML documents in a single file:

    impactgraph import kubernetes manifests.yaml --output architecture.yaml --review-output review.json

The importer currently supports Deployment, StatefulSet, DaemonSet, Job,
CronJob, Pod, Service, and Ingress. Service selectors, Ingress backends, and
literal service URLs in container environment values may be represented as
inferred dependency groups. Each group carries evidence and has provenance
"inferred". Inspect these links before relying on them.

Unsupported kinds are reported and skipped. No cluster connection, live status,
endpoint discovery, node/zone placement, or failure-domain inference is done.
Namespaces and replica counts are not treated as physical fault boundaries.

### Terraform JSON snapshots

Export a plan or state snapshot as JSON first:

    terraform show -json plan.tfplan > plan.json
    impactgraph import terraform plan.json --output architecture.yaml --review-output review.json

The importer supports Terraform JSON containing planned_values.root_module,
values.root_module, root_module, or a compatible root resources array. Nested
child modules are traversed. Managed resources are mapped heuristically to
broad ImpactGraph component kinds. Data sources are listed in the review report
and omitted from the architecture.

Raw HCL is not parsed. The importer does not execute Terraform, call providers,
read cloud APIs, or inspect live infrastructure. Terraform depends_on entries
are provisioning-order metadata, not proof of runtime availability dependencies;
they are retained in review metadata and never converted into dependency groups.
No availability domains are inferred from regions, zones, resource names,
provider names, or replica counts.

## Importer plugin contract

Third-party Python distributions may register entry points in the group
"impactgraph.importers.v1". The entry-point name is the CLI importer name:

    [project.entry-points."impactgraph.importers.v1"]
    my-platform = "my_package.impactgraph:importer"

The entry point may resolve to an object (or class with a zero-argument
constructor) exposing inspect(path), or directly to a callable accepting a
Path. It must return a two-item tuple: a validated
impactgraph_resilience.models.Architecture instance and a review dictionary.
The review should include source, imported/skipped counts, warnings, and
limitations. Imported relationships should set DependencyGroup.provenance to
"imported" or "inferred" and include concrete evidence.

Plugins are executable Python code loaded into the ImpactGraph process. Install
only plugins from trusted sources. Importers must be read-only and must not
perform apply, destroy, mutation, credential exfiltration, or network discovery
unless the user separately and explicitly invokes a different trusted tool.
