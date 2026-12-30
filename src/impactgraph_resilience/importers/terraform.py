"""Conservative Terraform JSON plan/state importer.

Input must be JSON emitted by terraform show -json (or a compatible state
snapshot). HCL is intentionally not parsed and ordering dependencies are not
promoted to runtime availability relationships.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ..loader import ModelLoadError
from ..models import Architecture, Component

MAX_TERRAFORM_JSON_BYTES = 10 * 1024 * 1024
MAX_TERRAFORM_JSON_DEPTH = 100
MAX_RESOURCES = 10_000


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _safe_id(address: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.:-]+", "-", address).strip("-._:") or "resource"
    digest = hashlib.sha256(address.encode("utf-8")).hexdigest()[:12]
    prefix = f"tf-{slug}"
    return prefix if len(prefix) <= 128 else f"{prefix[:115]}-{digest}"


def _resource_kind(resource_type: str) -> str:
    value = resource_type.lower()
    if any(token in value for token in ("database", "db_instance", "db_cluster", "rds", "postgres", "mysql", "mariadb", "sql_database", "dynamodb", "docdb", "cosmosdb")):
        return "database"
    if any(token in value for token in ("redis", "cache", "memcached", "elasticache")):
        return "cache"
    if any(token in value for token in ("queue", "sqs", "kafka", "rabbitmq", "pubsub", "servicebus")):
        return "queue"
    if any(token in value for token in ("load_balancer", "loadbalancer", "lb_", "aws_lb", "aws_elb", "azurerm_lb", "api_gateway")):
        return "load_balancer"
    if any(token in value for token in ("instance", "container", "kubernetes_deployment", "app_service", "function_app", "lambda_function", "compute")):
        return "service"
    if any(token in value for token in ("dns", "route53_record", "cloudflare_record")):
        return "external"
    return "other"


def _check_json_nesting(raw: str, source: Path) -> None:
    """Reject excessively nested JSON before the recursive standard-library parser sees it."""
    depth = 0
    in_string = False
    escaped = False
    for character in raw:
        if in_string:
            if escaped:
                escaped = False
            elif character == chr(92):
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character in "{[":
            depth += 1
            if depth > MAX_TERRAFORM_JSON_DEPTH:
                raise ModelLoadError(
                    f"Terraform JSON {source} exceeds maximum nesting depth "
                    f"{MAX_TERRAFORM_JSON_DEPTH}"
                )
        elif character in "}]":
            depth = max(0, depth - 1)


def _root_module(document: dict[str, Any]) -> dict[str, Any]:
    planned = document.get("planned_values")
    if not isinstance(planned, dict):
        planned = document.get("values")
    if isinstance(planned, dict) and isinstance(planned.get("root_module"), dict):
        return planned["root_module"]
    if isinstance(document.get("root_module"), dict):
        return document["root_module"]
    if isinstance(document.get("resources"), list):
        return {"resources": document["resources"], "child_modules": []}
    raise ModelLoadError(
        "Terraform JSON must contain planned_values.root_module, values.root_module, "
        "root_module, or a root resources array. Generate it with terraform show -json."
    )


def _walk_module(root: dict[str, Any]) -> list[dict[str, Any]]:
    resources: list[dict[str, Any]] = []
    pending = [(root, 0)]
    while pending:
        module, depth = pending.pop()
        if depth > 100:
            raise ModelLoadError("Terraform module nesting exceeds the supported depth of 100")
        items = module.get("resources", [])
        if isinstance(items, list):
            resources.extend(item for item in items if isinstance(item, dict))
        children = module.get("child_modules", [])
        if isinstance(children, list):
            pending.extend(
                (child, depth + 1)
                for child in children if isinstance(child, dict)
            )
        if len(resources) > MAX_RESOURCES:
            raise ModelLoadError(f"Terraform import exceeds the {MAX_RESOURCES}-resource limit")
    return resources


def inspect_terraform(path: str | Path) -> tuple[Architecture, dict[str, Any]]:
    """Import managed Terraform resources from a bounded Terraform JSON snapshot."""
    source = Path(path)
    if not source.is_file():
        raise ModelLoadError(f"File not found: {source}")
    try:
        if source.stat().st_size > MAX_TERRAFORM_JSON_BYTES:
            raise ModelLoadError(
                f"Terraform JSON exceeds the {MAX_TERRAFORM_JSON_BYTES}-byte input limit"
            )
        raw = source.read_text(encoding="utf-8")
        _check_json_nesting(raw, source)
        document = json.loads(
            raw,
            object_pairs_hook=_unique_object,
        )
    except ModelLoadError:
        raise
    except UnicodeDecodeError as exc:
        raise ModelLoadError(f"Terraform JSON {source} must be UTF-8 encoded") from exc
    except json.JSONDecodeError as exc:
        raise ModelLoadError(f"Invalid Terraform JSON at line {exc.lineno}, column {exc.colno}") from exc
    except RecursionError as exc:
        raise ModelLoadError(
            f"Terraform JSON {source} exceeds the parser's maximum recursion depth"
        ) from exc
    except ValueError as exc:
        raise ModelLoadError(f"Invalid Terraform JSON: {exc}") from exc
    except OSError as exc:
        raise ModelLoadError(f"Could not read Terraform JSON {source}: {exc}") from exc
    if not isinstance(document, dict):
        raise ModelLoadError("Terraform JSON root must be an object")

    raw_resources = _walk_module(_root_module(document))
    components: list[Component] = []
    addresses: set[str] = set()
    data_sources = 0
    providers: set[str] = set()
    resource_types: dict[str, int] = {}
    dependency_records: list[dict[str, Any]] = []
    dependencies_total = 0

    for resource in raw_resources:
        mode = resource.get("mode", "managed")
        if mode == "data":
            data_sources += 1
            continue
        if mode != "managed":
            continue
        address = resource.get("address")
        resource_type = resource.get("type")
        if not isinstance(address, str) or not address:
            raise ModelLoadError("Terraform managed resources must include a non-empty address")
        if not isinstance(resource_type, str) or not resource_type:
            raise ModelLoadError(f"Terraform resource {address!r} has no resource type")
        if address in addresses:
            raise ModelLoadError(f"Duplicate Terraform resource address: {address}")
        addresses.add(address)
        provider_name = resource.get("provider_name")
        provider = provider_name.rsplit("/", 1)[-1] if isinstance(provider_name, str) else "unknown"
        providers.add(provider)
        resource_types[resource_type] = resource_types.get(resource_type, 0) + 1
        tags = [
            f"terraform-type:{resource_type}"[:128],
            f"terraform-provider:{provider}"[:128],
        ]
        dependencies = resource.get("depends_on", [])
        if isinstance(dependencies, list):
            dependencies = [item for item in dependencies if isinstance(item, str)]
        else:
            dependencies = []
        if dependencies:
            dependencies_total += len(dependencies)
            if len(dependency_records) < 500:
                dependency_records.append({
                    "resource": address,
                    "depends_on": dependencies[:100],
                })
            tags.append(f"terraform-ordering-dependencies:{len(dependencies)}")
        components.append(Component(
            id=_safe_id(address),
            name=address[:256],
            kind=_resource_kind(resource_type),
            criticality="medium",
            tags=tags,
        ))

    if not components:
        raise ModelLoadError("No managed Terraform resources were found in the JSON snapshot")

    warnings = [
        "This import is a read-only snapshot. It does not execute Terraform plan, apply, refresh, or provider operations.",
        "Terraform depends_on and expression references describe provisioning order/data flow, not proof of runtime availability dependencies; they are retained as review metadata only.",
        "Resource types are mapped heuristically to broad ImpactGraph component kinds. Review every mapping before simulation.",
        "No failure domains or independence assumptions are inferred from regions, zones, replicas, modules, or provider names.",
    ]
    if data_sources:
        warnings.append(
            f"{data_sources} Terraform data source(s) were omitted because they are configuration lookups, not managed infrastructure resources."
        )
    report = {
        "source": source.name,
        "resources_seen": len(raw_resources),
        "managed_resources_imported": len(components),
        "data_sources_skipped": data_sources,
        "providers": sorted(providers),
        "resource_types": dict(sorted(resource_types.items())),
        "ordering_dependencies_found": dependencies_total,
        "ordering_dependency_samples": dependency_records,
        "dependency_groups_inferred": 0,
        "warnings": warnings,
        "limitations": [
            "Accepts Terraform JSON snapshots, not raw HCL.",
            "Does not call Terraform or cloud-provider APIs.",
            "Does not infer runtime service dependencies or failure-domain membership.",
            "Sensitive values from the input JSON are not copied into component tags.",
        ],
    }
    architecture = Architecture(
        system={
            "id": _safe_id(source.stem),
            "name": f"Terraform import: {source.name}",
        },
        components=components,
    )
    return architecture, report
