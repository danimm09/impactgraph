"""Strict YAML loading and Pydantic validation helpers."""
from __future__ import annotations

from pathlib import Path
from typing import Type, TypeVar

import yaml
from pydantic import ValidationError
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode

from .models import Architecture, PolicyFile, Scenario

T = TypeVar("T")
MAX_YAML_BYTES = 5 * 1024 * 1024
MAX_OBJECT_NODES = 100_000
MAX_OBJECT_DEPTH = 100


class ModelLoadError(ValueError):
    """Raised when a source file cannot be safely loaded or validated."""


class StrictSafeLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of overwriting them."""


def _construct_unique_mapping(loader: StrictSafeLoader, node: MappingNode, deep: bool = False) -> dict:
    loader.flatten_mapping(node)
    mapping: dict = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise ConstructorError(
                "while constructing a mapping", node.start_mark,
                "found an unhashable mapping key", key_node.start_mark,
            ) from exc
        if duplicate:
            raise ConstructorError(
                "while constructing a mapping", node.start_mark,
                f"found duplicate key {key!r}", key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


StrictSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


def _check_object_complexity(value: object, source: Path) -> None:
    """Bound parsed structure size/depth and reject cyclic YAML aliases."""
    count = 0
    active: set[int] = set()
    visited: set[int] = set()

    def walk(item: object, depth: int) -> None:
        nonlocal count
        count += 1
        if count > MAX_OBJECT_NODES:
            raise ModelLoadError(f"YAML structure in {source} exceeds {MAX_OBJECT_NODES} nodes")
        if depth > MAX_OBJECT_DEPTH:
            raise ModelLoadError(f"YAML structure in {source} exceeds maximum depth {MAX_OBJECT_DEPTH}")
        if isinstance(item, (dict, list)):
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


def load_yaml_mapping(path: str | Path) -> dict:
    source = Path(path)
    if not source.is_file():
        raise ModelLoadError(f"File not found: {source}")
    try:
        size = source.stat().st_size
        if size > MAX_YAML_BYTES:
            raise ModelLoadError(
                f"File {source} is {size} bytes; maximum supported YAML size is {MAX_YAML_BYTES} bytes"
            )
        with source.open("r", encoding="utf-8") as handle:
            data = yaml.load(handle, Loader=StrictSafeLoader)
    except UnicodeDecodeError as exc:
        raise ModelLoadError(f"File {source} must be UTF-8 encoded") from exc
    except OSError as exc:
        raise ModelLoadError(f"Could not read {source}: {exc}") from exc
    except (yaml.YAMLError, RecursionError) as exc:
        problem = getattr(exc, "problem", None) or str(exc)
        mark = getattr(exc, "problem_mark", None)
        location = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise ModelLoadError(f"Invalid YAML in {source}{location}: {problem}") from exc
    if not isinstance(data, dict):
        raise ModelLoadError(f"Expected a YAML mapping in {source}")
    _check_object_complexity(data, source)
    return data


def _parse(path: str | Path, model: Type[T]) -> T:
    data = load_yaml_mapping(path)
    try:
        return model.model_validate(data)  # type: ignore[attr-defined,no-any-return]
    except ValidationError as exc:
        details = "\n".join(
            f"  - {' → '.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in exc.errors()
        )
        raise ModelLoadError(f"Invalid {model.__name__} in {path}:\n{details}") from exc


def load_architecture(path: str | Path) -> Architecture:
    return _parse(path, Architecture)


def load_scenario(path: str | Path) -> Scenario:
    return _parse(path, Scenario)


def load_policies(path: str | Path) -> PolicyFile:
    return _parse(path, PolicyFile)


def load_temporal_scenario(path: str | Path):
    from .temporal import TemporalScenario

    return _parse(path, TemporalScenario)


def load_temporal_scenario(path: str | Path):
    from .temporal import TemporalScenario

    return _parse(path, TemporalScenario)
