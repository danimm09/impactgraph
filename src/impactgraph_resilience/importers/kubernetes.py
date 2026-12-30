"""Conservative Kubernetes manifest importer.

Only explicit workload, Service and Ingress objects are modeled. Relationships
are marked inferred and must be reviewed before they are used as contracts.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from ..loader import MAX_YAML_BYTES, ModelLoadError, StrictSafeLoader
from ..models import Architecture, Component, DependencyGroup

SUPPORTED_KINDS = {
    "Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Pod",
    "Service", "Ingress",
}
WORKLOAD_KINDS = {"Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Pod"}


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_id(prefix: str, value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.:-]+", "-", value).strip("-._:") or "resource"
    if not slug[0].isalnum():
        slug = f"resource-{slug}"
    candidate = f"{prefix}-{slug}"
    if len(candidate) > 128:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
        candidate = f"{candidate[:115]}-{digest}"
    return candidate


def _check_complexity(value: object, source: Path) -> None:
    count = 0
    visited: set[int] = set()
    active: set[int] = set()

    def walk(item: object, depth: int) -> None:
        nonlocal count
        count += 1
        if count > 100_000 or depth > 100:
            raise ModelLoadError(f"Kubernetes manifest {source} exceeds parsing limits")
        if not isinstance(item, (dict, list)):
            return
        identity = id(item)
        if identity in active:
            raise ModelLoadError(f"Recursive YAML aliases are not supported in {source}")
        if identity in visited:
            return
        active.add(identity)
        children = item.items() if isinstance(item, dict) else enumerate(item)
        for key, child in children:
            if isinstance(item, dict):
                walk(key, depth + 1)
            walk(child, depth + 1)
        active.remove(identity)
        visited.add(identity)

    walk(value, 0)


def _documents(source: Path) -> list[dict[str, Any]]:
    if not source.is_file():
        raise ModelLoadError(f"File not found: {source}")
    try:
        if source.stat().st_size > MAX_YAML_BYTES:
            raise ModelLoadError(
                f"Kubernetes manifest exceeds the {MAX_YAML_BYTES}-byte input limit"
            )
        text = source.read_text(encoding="utf-8")
        documents: list[dict[str, Any]] = []
        for document in yaml.load_all(text, Loader=StrictSafeLoader):
            if document is None:
                continue
            if not isinstance(document, dict):
                raise ModelLoadError("Each Kubernetes YAML document must be a mapping")
            _check_complexity(document, source)
            documents.append(document)
            if len(documents) > 10_000:
                raise ModelLoadError("Kubernetes manifest contains too many YAML documents")
        return documents
    except UnicodeDecodeError as exc:
        raise ModelLoadError(f"Kubernetes manifest {source} must be UTF-8 encoded") from exc
    except (OSError, yaml.YAMLError, RecursionError) as exc:
        raise ModelLoadError(f"Could not safely parse Kubernetes manifest {source}: {exc}") from exc


def _identity(document: dict[str, Any]) -> tuple[str, str, str] | None:
    kind = document.get("kind")
    metadata = _mapping(document.get("metadata"))
    name = metadata.get("name")
    if not isinstance(kind, str) or not isinstance(name, str) or not name.strip():
        return None
    namespace = metadata.get("namespace", "default")
    if not isinstance(namespace, str) or not namespace.strip():
        namespace = "default"
    return kind, namespace, name.strip()


def _pod_template(document: dict[str, Any], kind: str) -> tuple[dict[str, Any], dict[str, Any]]:
    spec = _mapping(document.get("spec"))
    if kind == "Pod":
        return _mapping(document.get("metadata")), spec
    if kind == "CronJob":
        job_template = _mapping(spec.get("jobTemplate"))
        job_spec = _mapping(job_template.get("spec"))
        template = _mapping(job_spec.get("template"))
    else:
        template = _mapping(spec.get("template"))
    return _mapping(template.get("metadata")), _mapping(template.get("spec"))


def _container_records(pod_spec: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for field in ("initContainers", "containers", "ephemeralContainers"):
        value = pod_spec.get(field, [])
        if isinstance(value, list):
            records.extend(item for item in value if isinstance(item, dict))
    return records


def _group(group_id: str, consumer: str, provider: str, evidence: str) -> DependencyGroup:
    return DependencyGroup(
        id=group_id,
        consumer=consumer,
        providers=[provider],
        mode="all",
        on_below_threshold="fail_closed",
        provenance="inferred",
        evidence=evidence[:2000],
    )


def _backend_services(ingress: dict[str, Any]) -> set[str]:
    spec = _mapping(ingress.get("spec"))
    found: set[str] = set()

    def add_backend(value: Any) -> None:
        backend = _mapping(value)
        service = _mapping(backend.get("service"))
        name = service.get("name")
        if isinstance(name, str) and name:
            found.add(name)

    add_backend(spec.get("defaultBackend"))
    rules = spec.get("rules", [])
    if isinstance(rules, list):
        for rule in rules:
            http = _mapping(_mapping(rule).get("http"))
            paths = http.get("paths", [])
            if isinstance(paths, list):
                for path in paths:
                    add_backend(_mapping(path).get("backend"))
    return found


def _environment_service_references(
    containers: list[dict[str, Any]],
    namespace: str,
    services: dict[tuple[str, str], str],
) -> set[tuple[str, str]]:
    references: set[tuple[str, str]] = set()
    for container in containers:
        env = container.get("env", [])
        if not isinstance(env, list):
            continue
        for item in env:
            value = _mapping(item).get("value")
            if not isinstance(value, str) or not value:
                continue
            candidate = value.strip()
            parsed = urlsplit(candidate if "://" in candidate else f"//{candidate}")
            host = (parsed.hostname or "").lower()
            for service_namespace, service_name in services:
                short = service_name.lower()
                fqdn = f"{short}.{service_namespace.lower()}.svc"
                if host == short and service_namespace == namespace:
                    references.add((service_namespace, service_name))
                elif host in {fqdn, f"{fqdn}.cluster.local"}:
                    references.add((service_namespace, service_name))
    return references


def inspect_kubernetes(path: str | Path) -> tuple[Architecture, dict[str, Any]]:
    """Import supported Kubernetes YAML documents and return a review report.

    The importer does not connect to a cluster, resolve live endpoints, infer
    physical failure domains, or treat references as verified runtime evidence.
    """
    source = Path(path)
    documents = _documents(source)
    components: list[Component] = []
    groups: list[DependencyGroup] = []
    workloads: list[tuple[str, str, dict[str, Any], list[dict[str, Any]]]] = []
    service_ids: dict[tuple[str, str], str] = {}
    ingress_items: list[tuple[str, str, dict[str, Any]]] = []
    identities: set[tuple[str, str, str]] = set()
    unsupported: dict[str, int] = {}
    imported_kinds: dict[str, int] = {}

    for document in documents:
        identity = _identity(document)
        if identity is None:
            raise ModelLoadError("Kubernetes resources require kind and metadata.name")
        kind, namespace, name = identity
        if kind not in SUPPORTED_KINDS:
            unsupported[kind] = unsupported.get(kind, 0) + 1
            continue
        if identity in identities:
            raise ModelLoadError(
                f"Duplicate Kubernetes resource identity: {kind} {namespace}/{name}"
            )
        identities.add(identity)
        metadata = _mapping(document.get("metadata"))
        resource_id = _safe_id("k8s", f"{namespace}-{kind.lower()}-{name}")
        tags = [f"k8s-kind:{kind}", f"k8s-namespace:{namespace}"]
        labels = _mapping(metadata.get("labels"))
        for key, value in list(labels.items())[:20]:
            if isinstance(key, str) and isinstance(value, (str, int, float, bool)):
                tags.append(f"k8s-label:{key}={value}"[:128])

        component_kind = "service"
        if kind == "Service":
            spec = _mapping(document.get("spec"))
            service_type = spec.get("type", "ClusterIP")
            tags.append(f"k8s-service-type:{service_type}"[:128])
            if service_type == "LoadBalancer":
                component_kind = "load_balancer"
            external_name = spec.get("externalName")
            if isinstance(external_name, str):
                tags.append(f"k8s-external-name:{external_name}"[:128])
            service_ids[(namespace, name)] = resource_id
        elif kind == "Ingress":
            component_kind = "load_balancer"
            ingress_items.append((resource_id, namespace, document))
        else:
            pod_metadata, pod_spec = _pod_template(document, kind)
            workload_labels = _mapping(pod_metadata.get("labels"))
            records = _container_records(pod_spec)
            for record in records:
                image = record.get("image")
                if isinstance(image, str) and image:
                    tags.append(f"k8s-image:{image}"[:128])
            for probe in ("readinessProbe", "livenessProbe", "startupProbe"):
                if any(probe in _mapping(record) for record in records):
                    tags.append(f"k8s-probe:{probe}")
            workloads.append((resource_id, namespace, workload_labels, records))

        components.append(Component(
            id=resource_id,
            name=f"{kind} {namespace}/{name}",
            kind=component_kind,
            criticality="medium",
            tags=sorted(set(tags))[:100],
        ))
        imported_kinds[kind] = imported_kinds.get(kind, 0) + 1

    if not components:
        raise ModelLoadError(
            "No supported Kubernetes resources found. Supported kinds: "
            + ", ".join(sorted(SUPPORTED_KINDS))
        )

    component_by_identity = {
        (item.id.split("-")[1] if False else item.name): item.id for item in components
    }
    del component_by_identity
    service_documents = {
        (namespace, name): document
        for document in documents
        if (identity := _identity(document)) is not None
        and identity[0] == "Service"
        and (namespace := identity[1], name := identity[2]) in service_ids
    }
    inferred_pairs: set[tuple[str, str]] = set()

    workload_count_by_service: dict[tuple[str, str], list[str]] = {}
    for (namespace, service_name), service_id in service_ids.items():
        document = service_documents[(namespace, service_name)]
        selector = _mapping(_mapping(document.get("spec")).get("selector"))
        if not selector:
            continue
        matches = [
            workload_id
            for workload_id, workload_namespace, labels, _ in workloads
            if workload_namespace == namespace
            and all(labels.get(key) == value for key, value in selector.items())
        ]
        if matches:
            for provider_id in matches:
                pair = (service_id, provider_id)
                if pair not in inferred_pairs:
                    groups.append(_group(
                        _safe_id("k8s-service-target", f"{service_id}-{provider_id}"),
                        service_id,
                        provider_id,
                        f"Service {namespace}/{service_name} selector matches a workload pod-template label set.",
                    ))
                    inferred_pairs.add(pair)
            workload_count_by_service[(namespace, service_name)] = matches
        else:
            workload_count_by_service[(namespace, service_name)] = []
    for ingress_id, namespace, ingress in ingress_items:
        for service_name in sorted(_backend_services(ingress)):
            provider_id = service_ids.get((namespace, service_name))
            if provider_id is None:
                continue
            pair = (ingress_id, provider_id)
            if pair not in inferred_pairs:
                groups.append(_group(
                    _safe_id("k8s-ingress-backend", f"{ingress_id}-{provider_id}"),
                    ingress_id,
                    provider_id,
                    f"Ingress backend explicitly references Service {namespace}/{service_name}.",
                ))
                inferred_pairs.add(pair)

    for workload_id, namespace, _, containers in workloads:
        references = _environment_service_references(containers, namespace, service_ids)
        for service_namespace, service_name in sorted(references):
            provider_id = service_ids[(service_namespace, service_name)]
            pair = (workload_id, provider_id)
            if pair not in inferred_pairs:
                groups.append(_group(
                    _safe_id("k8s-env-reference", f"{workload_id}-{provider_id}"),
                    workload_id,
                    provider_id,
                    f"A literal container environment value references Service "
                    f"{service_namespace}/{service_name}; verify this is a runtime dependency.",
                ))
                inferred_pairs.add(pair)

    warnings = [
        "This is a manifest-only import; no cluster API, live pod status, endpoint health, or runtime traffic is queried.",
        "No physical failure domains are inferred from namespaces, labels, or replica counts.",
        "Selector, Ingress backend, and literal environment references are inferred relationships. Review them before using them as resilience contracts.",
    ]
    if unsupported:
        warnings.append(
            "Unsupported resource kinds were skipped: "
            + ", ".join(f"{kind} ({count})" for kind, count in sorted(unsupported.items()))
        )
    if any(not items for items in workload_count_by_service.values()):
        warnings.append("One or more Services have selectors that matched no imported workload in this manifest set.")
    architecture = Architecture(
        system={
            "id": _safe_id("k8s", source.stem),
            "name": f"Kubernetes import: {source.name}",
        },
        components=components,
        dependency_groups=groups,
    )
    report = {
        "source": source.name,
        "resources_seen": len(documents),
        "resources_imported": len(components),
        "resources_skipped": sum(unsupported.values()),
        "kinds_imported": dict(sorted(imported_kinds.items())),
        "dependency_groups_inferred": len(groups),
        "unsupported_kinds": dict(sorted(unsupported.items())),
        "warnings": warnings,
        "limitations": [
            "No cluster connection or discovery.",
            "No runtime telemetry or health-state import.",
            "No node, zone, region, or storage failure-domain inference.",
            "No proof that imported references are functional availability dependencies.",
        ],
    }
    return architecture, report
