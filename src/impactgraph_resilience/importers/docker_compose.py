"""Conservative Docker Compose importer.

Compose ``depends_on`` describes startup ordering/readiness, not proof of a
runtime functional dependency. Imported edges are therefore optional and
fail-open until a user reviews and edits their semantics.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from ..loader import ModelLoadError, load_yaml_mapping
from ..models import Architecture


def _slug(value: str, *, max_length: int = 128) -> str:
    """Convert arbitrary Compose names into stable bounded ImpactGraph IDs."""
    normalized = re.sub(r"[^A-Za-z0-9_.:-]+", "-", value).strip("-._:") or "service"
    if not normalized[0].isalnum():
        normalized = f"service-{normalized}"
    if len(normalized) > max_length:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
        normalized = f"{normalized[:max_length - len(digest) - 1]}-{digest}"
    return normalized


def _depends_on(value: Any, service: str) -> list[tuple[str, str]]:
    """Normalize Compose v2/v3 list and map forms to provider/condition pairs."""
    if value is None:
        return []
    if isinstance(value, list):
        if not all(isinstance(item, str) for item in value):
            raise ModelLoadError(f"Docker Compose service {service!r}: depends_on list must contain service names")
        return [(item, "service_started (list syntax)") for item in value]
    if isinstance(value, dict):
        result: list[tuple[str, str]] = []
        for provider, options in value.items():
            if not isinstance(provider, str):
                raise ModelLoadError(f"Docker Compose service {service!r}: depends_on keys must be service names")
            if options is None:
                options = {}
            if not isinstance(options, dict):
                raise ModelLoadError(f"Docker Compose service {service!r}: depends_on entry for {provider!r} must be a mapping")
            condition = options.get("condition", "service_started")
            if not isinstance(condition, str):
                raise ModelLoadError(f"Docker Compose service {service!r}: invalid depends_on condition for {provider!r}")
            result.append((provider, condition))
        return result
    raise ModelLoadError(f"Docker Compose service {service!r}: depends_on must be a list or mapping")


def import_docker_compose(path: str | Path) -> Architecture:
    """Convert a Compose services file into a conservative ImpactGraph model."""
    source = Path(path)
    document = load_yaml_mapping(source)
    services = document.get("services")
    if not isinstance(services, dict) or not services:
        raise ModelLoadError(f"Docker Compose file {source} must define a non-empty services mapping")

    service_ids: dict[str, str] = {}
    for service_name in services:
        if not isinstance(service_name, str) or not service_name.strip():
            raise ModelLoadError("Docker Compose service names must be non-empty strings")
        candidate = _slug(service_name)
        if candidate in service_ids.values():
            raise ModelLoadError(f"Docker Compose service names collide after normalization: {service_name!r}")
        service_ids[service_name] = candidate

    components: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    group_ids: set[str] = set()
    for service_name, definition in sorted(services.items()):
        if not isinstance(definition, dict):
            raise ModelLoadError(f"Docker Compose service {service_name!r} must be a mapping")
        component_id = service_ids[service_name]
        networks = definition.get("networks") or []
        if isinstance(networks, dict):
            network_names = list(networks)
            if not all(isinstance(item, str) and item.strip() for item in network_names):
                raise ModelLoadError(f"Docker Compose service {service_name!r}: network names must be non-empty strings")
        elif isinstance(networks, list) and all(isinstance(item, str) for item in networks):
            network_names = networks
        elif isinstance(networks, list):
            raise ModelLoadError(f"Docker Compose service {service_name!r}: network list must contain strings")
        else:
            raise ModelLoadError(f"Docker Compose service {service_name!r}: networks must be a list or mapping")
        tags = [f"compose-network:{item}" for item in sorted(network_names)]
        profiles = definition.get("profiles") or []
        if not isinstance(profiles, list) or not all(isinstance(profile, str) and profile.strip() for profile in profiles):
            raise ModelLoadError(f"Docker Compose service {service_name!r}: profiles must be a list of non-empty strings")
        tags.extend(f"compose-profile:{profile}" for profile in profiles)
        components.append({
            "id": component_id,
            "name": service_name,
            "kind": "service",
            "criticality": "medium",
            "tags": sorted(set(tags)),
            "description": f"Imported from Docker Compose service '{service_name}'. Review the model before relying on its dependency semantics.",
        })
        for provider, condition in _depends_on(definition.get("depends_on"), service_name):
            if provider not in service_ids:
                raise ModelLoadError(
                    f"Docker Compose service {service_name!r} depends_on unknown service {provider!r}"
                )
            evidence = (
                f"Imported from {source.name}: service '{service_name}' declares depends_on '{provider}' "
                f"with condition '{condition}'. Compose startup/readiness ordering does not prove a runtime functional dependency."
            )
            group_id = _slug(f"compose-dep-{service_name}-{provider}")
            if group_id in group_ids:
                raise ModelLoadError(f"Docker Compose dependency group IDs collide after normalization: {group_id!r}")
            group_ids.add(group_id)
            groups.append({
                "id": group_id,
                "consumer": component_id,
                "providers": [service_ids[provider]],
                "mode": "optional",
                "on_below_threshold": "fail_open",
                "provenance": "imported",
                "evidence": evidence,
                "description": "Imported startup/readiness relationship; confirm runtime semantics before changing this to a blocking dependency.",
            })

    project_name = document.get("name") or source.stem
    system_id = _slug(str(project_name)).lower()
    model = {
        "version": 1,
        "system": {
            "id": system_id,
            "name": str(project_name),
            "description": f"Conservative architecture import from Docker Compose file {source.name}.",
        },
        "components": components,
        "dependency_groups": groups,
    }
    try:
        return Architecture.model_validate(model)
    except ValueError as exc:
        raise ModelLoadError(f"Could not convert Docker Compose file {source}: {exc}") from exc
