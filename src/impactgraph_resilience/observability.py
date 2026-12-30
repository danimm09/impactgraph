"""Read-only Prometheus text snapshot adapter.

This adapter parses a bounded local text exposition and interprets only metrics
whose names and state values have been explicitly configured. It never scrapes,
polls, authenticates to, or modifies a Prometheus server.
"""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from typing import Any

from pydantic import Field, field_validator

from .models import Architecture, State, StrictModel

MAX_PROMETHEUS_BYTES = 4 * 1024 * 1024
MAX_PROMETHEUS_SAMPLES = 50_000
MAX_PROMETHEUS_LINE_BYTES = 65_536
MAX_LABELS_PER_SAMPLE = 32
MAX_LABEL_VALUE_LENGTH = 512
MAX_OBSERVATION_TIMESTAMP_MS = (1 << 63) - 1


def _utf8_size(value: str, *, context: str) -> int:
    try:
        return len(value.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValueError(f"{context} must contain valid UTF-8 text") from exc


_METRIC_NAME = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
_LABEL_NAME = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_SAMPLE_PREFIX = re.compile(
    r"^(?P<metric>[a-zA-Z_:][a-zA-Z0-9_:]*)"
    r"(?:\{(?P<labels>.*)\})?\s+"
    r"(?P<value>[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"(?:\s+(?P<timestamp>(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?))?$"
)


class PrometheusObservationMapping(StrictModel):
    """Explicit metric-to-component state mapping."""

    component_label: str = Field(default="impactgraph_component_id", max_length=128)
    state_metric_name: str = Field(default="impactgraph_component_state", max_length=256)
    availability_metric_name: str = Field(default="up", max_length=256)
    stale_after_ms: int = Field(default=300_000, ge=0, le=86_400_000)
    state_values: dict[str, State] = Field(max_length=100, default_factory=lambda: {
        "0": State.HEALTHY,
        "1": State.DEGRADED,
        "2": State.UNAVAILABLE,
    })

    @field_validator("state_values")
    @classmethod
    def validate_state_values(cls, value: dict[str, State]) -> dict[str, State]:
        if any(not key.strip() or len(key) > 32 for key in value):
            raise ValueError("state_values keys must contain 1–32 non-whitespace characters")
        return value

    @field_validator("component_label")
    @classmethod
    def validate_component_label(cls, value: str) -> str:
        value = value.strip()
        if not _LABEL_NAME.fullmatch(value):
            raise ValueError("component_label must be a valid Prometheus label name")
        return value

    @field_validator("state_metric_name", "availability_metric_name")
    @classmethod
    def validate_metric_name(cls, value: str) -> str:
        value = value.strip()
        if not _METRIC_NAME.fullmatch(value):
            raise ValueError("Metric names must use the Prometheus metric-name character set")
        return value


class ComponentObservation(StrictModel):
    state: State
    metric: str
    value: float
    timestamp_ms: int
    age_ms: int


class PrometheusObservationReport(StrictModel):
    version: int = 1
    snapshot_time_ms: int
    sample_count: int
    components_observed: int
    samples_missing_component_label: int = 0
    components: dict[str, ComponentObservation]
    stale_components: list[str]
    ambiguous_components: list[str]
    unsupported_values: dict[str, float]
    unmapped_components: list[str]
    warnings: list[str]


def _parse_labels(raw: str | None, line_number: int) -> dict[str, str]:
    if not raw:
        return {}
    labels: dict[str, str] = {}
    index = 0
    while index < len(raw):
        match = re.match(r"\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*", raw[index:])
        if match is None:
            raise ValueError(f"Invalid label syntax on line {line_number}")
        name = match.group(1)
        index += match.end()
        if index >= len(raw) or raw[index] != '"':
            raise ValueError(f"Label {name!r} must have a quoted value on line {line_number}")
        start = index
        index += 1
        escaped = False
        while index < len(raw):
            char = raw[index]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                index += 1
                break
            index += 1
        else:
            raise ValueError(f"Unterminated label value for {name!r} on line {line_number}")
        try:
            value = json.loads(raw[start:index])
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid quoted label value for {name!r} on line {line_number}") from exc
        if not isinstance(value, str):
            raise ValueError(f"Label {name!r} must be a string on line {line_number}")
        _utf8_size(value, context=f"Label {name!r} on line {line_number}")
        if len(value) > MAX_LABEL_VALUE_LENGTH:
            raise ValueError(f"Label {name!r} is too long on line {line_number}")
        if name in labels:
            raise ValueError(f"Duplicate label {name!r} on line {line_number}")
        labels[name] = value
        if len(labels) > MAX_LABELS_PER_SAMPLE:
            raise ValueError(f"Too many labels on line {line_number}")
        if index < len(raw):
            if raw[index] != ",":
                raise ValueError(f"Expected comma after label {name!r} on line {line_number}")
            index += 1
            if index == len(raw):
                raise ValueError(f"Trailing comma in labels on line {line_number}")
    return labels


def parse_prometheus_text(exposition: str) -> list[dict[str, Any]]:
    """Parse bounded Prometheus text exposition samples without network access."""
    if not isinstance(exposition, str):
        raise ValueError("Prometheus exposition must be text")
    if _utf8_size(exposition, context="Prometheus exposition") > MAX_PROMETHEUS_BYTES:
        raise ValueError(f"Prometheus exposition exceeds the {MAX_PROMETHEUS_BYTES}-byte limit")
    samples: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(exposition.splitlines(), start=1):
        if _utf8_size(raw_line, context=f"Prometheus line {line_number}") > MAX_PROMETHEUS_LINE_BYTES:
            raise ValueError(f"Prometheus line {line_number} exceeds the {MAX_PROMETHEUS_LINE_BYTES}-byte limit")
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _SAMPLE_PREFIX.fullmatch(line)
        if match is None:
            raise ValueError(f"Invalid or unsupported Prometheus sample syntax on line {line_number}")
        metric = match.group("metric")
        labels = _parse_labels(match.group("labels"), line_number)
        try:
            value = float(match.group("value"))
            if not math.isfinite(value):
                raise ValueError("non-finite sample value")
            timestamp_raw = match.group("timestamp")
            timestamp_ms = None
            if timestamp_raw is not None:
                timestamp_value = float(timestamp_raw)
                if not math.isfinite(timestamp_value) or timestamp_value > MAX_OBSERVATION_TIMESTAMP_MS:
                    raise ValueError("timestamp is outside the supported millisecond range")
                timestamp_ms = int(round(timestamp_value))
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"Invalid numeric sample on line {line_number}: {exc}") from exc
        samples.append({
            "metric": metric,
            "labels": labels,
            "value": value,
            "timestamp_ms": timestamp_ms,
            "line": line_number,
        })
        if len(samples) > MAX_PROMETHEUS_SAMPLES:
            raise ValueError(f"Prometheus exposition exceeds sample limit ({MAX_PROMETHEUS_SAMPLES} samples)")
    return samples


def observe_prometheus_snapshot(
    architecture: Architecture,
    exposition: str,
    *,
    observed_at_ms: int,
    mapping: PrometheusObservationMapping | None = None,
) -> PrometheusObservationReport:
    """Map explicitly configured status metrics to known components.

    The default state metric maps 0=HEALTHY, 1=DEGRADED, 2=UNAVAILABLE.
    The fallback up metric maps 0=UNAVAILABLE and 1=HEALTHY. Stale,
    future-dated, conflicting, or unsupported samples do not set a state.
    """
    if not 0 <= observed_at_ms <= MAX_OBSERVATION_TIMESTAMP_MS:
        raise ValueError("observed_at_ms must be a non-negative 64-bit Unix timestamp in milliseconds")
    selected_mapping = mapping or PrometheusObservationMapping()
    samples = parse_prometheus_text(exposition)
    component_ids = {component.id for component in architecture.components}
    candidates: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    unmapped: set[str] = set()
    missing_component_label = 0

    wanted_metrics = {
        selected_mapping.state_metric_name,
        selected_mapping.availability_metric_name,
    }
    for sample in samples:
        if sample["metric"] not in wanted_metrics:
            continue
        component_id = sample["labels"].get(selected_mapping.component_label)
        if not component_id:
            missing_component_label += 1
            continue
        if component_id not in component_ids:
            unmapped.add(component_id)
            continue
        timestamp = sample["timestamp_ms"]
        sample["effective_timestamp_ms"] = observed_at_ms if timestamp is None else timestamp
        candidates[component_id][sample["metric"]].append(sample)

    observed: dict[str, ComponentObservation] = {}
    stale: set[str] = set()
    ambiguous: set[str] = set()
    unsupported: dict[str, float] = {}

    for component_id, by_metric in candidates.items():
        metric_name = (
            selected_mapping.state_metric_name
            if by_metric.get(selected_mapping.state_metric_name)
            else selected_mapping.availability_metric_name
        )
        metric_samples = by_metric.get(metric_name, [])
        newest_time = max(item["effective_timestamp_ms"] for item in metric_samples)
        newest = [
            item for item in metric_samples
            if item["effective_timestamp_ms"] == newest_time
        ]
        values = {item["value"] for item in newest}
        if len(values) != 1:
            ambiguous.add(component_id)
            continue
        sample = newest[0]
        age = observed_at_ms - newest_time
        if age < 0:
            ambiguous.add(component_id)
            continue
        if age > selected_mapping.stale_after_ms:
            stale.add(component_id)
            continue

        value = sample["value"]
        if metric_name == selected_mapping.state_metric_name:
            key = str(int(value)) if value.is_integer() else ""
            state = selected_mapping.state_values.get(key)
        elif value == 0:
            state = State.UNAVAILABLE
        elif value == 1:
            state = State.HEALTHY
        else:
            state = None

        if state is None:
            unsupported[component_id] = value
            continue
        observed[component_id] = ComponentObservation(
            state=state,
            metric=metric_name,
            value=value,
            timestamp_ms=newest_time,
            age_ms=age,
        )

    warnings = [
        "This is a read-only snapshot import. ImpactGraph does not scrape, poll, authenticate to, or modify a Prometheus server.",
        "Only the configured component label and the two explicit status metrics are interpreted. Other metrics are ignored.",
        "The default state mapping is 0=HEALTHY, 1=DEGRADED, 2=UNAVAILABLE; the up metric maps only 0=UNAVAILABLE and 1=HEALTHY.",
        "Missing, stale, future-dated, ambiguous, or unsupported samples do not overwrite the architecture's declared initial state.",
    ]
    if unmapped:
        warnings.append("Some metric samples referenced component IDs not present in the submitted architecture.")
    if missing_component_label:
        warnings.append(
            f"{missing_component_label} relevant sample(s) did not include the configured component label and were ignored."
        )
    if ambiguous:
        warnings.append("Some components had conflicting or future-dated samples at the newest timestamp; no state was applied.")
    if stale:
        warnings.append("Some component status samples exceeded the configured freshness window; no state was applied.")
    if unsupported:
        warnings.append("Some status metric values were not covered by the explicit mapping; no state was applied.")

    return PrometheusObservationReport(
        snapshot_time_ms=observed_at_ms,
        sample_count=len(samples),
        components_observed=len(observed),
        samples_missing_component_label=missing_component_label,
        components=observed,
        stale_components=sorted(stale),
        ambiguous_components=sorted(ambiguous),
        unsupported_values=dict(sorted(unsupported.items())),
        unmapped_components=sorted(unmapped),
        warnings=warnings,
    )
