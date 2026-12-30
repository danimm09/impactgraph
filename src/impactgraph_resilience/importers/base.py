"""Public contract and registry for third-party architecture importers."""
from __future__ import annotations

from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, Protocol

from ..loader import ModelLoadError
from ..models import Architecture

IMPORTER_ENTRY_POINT_GROUP = "impactgraph.importers.v1"


class ArchitectureImporter(Protocol):
    """Plugin contract: inspect a local source and return a model plus review report."""

    def inspect(self, source: Path) -> tuple[Architecture, dict[str, Any]]:
        """Read source without mutating infrastructure or applying configuration."""
        ...


def available_importers() -> tuple[str, ...]:
    """Return built-in and installed plugin importer names without loading plugins."""
    names = {"docker-compose", "kubernetes", "terraform"}
    try:
        names.update(point.name for point in entry_points(group=IMPORTER_ENTRY_POINT_GROUP))
    except (TypeError, ValueError):
        pass
    return tuple(sorted(names))


def inspect_importer(name: str, source: str | Path) -> tuple[Architecture, dict[str, Any]]:
    """Run one explicitly selected built-in or installed entry-point importer.

    Plugins are executable Python code and must be installed from a trusted source.
    An entry point may expose an importer object/class with inspect(path), or a
    callable accepting path and returning (Architecture, review_dict).
    """
    from .docker_compose import inspect_docker_compose
    from .kubernetes import inspect_kubernetes
    from .terraform import inspect_terraform

    builtins = {
        "docker-compose": inspect_docker_compose,
        "kubernetes": inspect_kubernetes,
        "terraform": inspect_terraform,
    }
    source_path = Path(source)
    importer: Any = builtins.get(name)
    if importer is None:
        matches = [
            point for point in entry_points(group=IMPORTER_ENTRY_POINT_GROUP)
            if point.name == name
        ]
        if not matches:
            raise ModelLoadError(
                f"Unknown importer {name!r}. Available importers: {', '.join(available_importers())}"
            )
        if len(matches) > 1:
            raise ModelLoadError(f"Multiple installed plugins claim importer name {name!r}")
        try:
            loaded = matches[0].load()
            plugin = loaded() if isinstance(loaded, type) else loaded
        except Exception as exc:
            raise ModelLoadError(f"Could not load importer plugin {name!r}: {exc}") from exc
        importer = getattr(plugin, "inspect", plugin)

    if not callable(importer):
        raise ModelLoadError(f"Importer {name!r} does not expose a callable inspect(path)")
    try:
        result = importer(source_path)
    except ModelLoadError:
        raise
    except Exception as exc:
        raise ModelLoadError(f"Importer {name!r} failed: {exc}") from exc
    if (
        not isinstance(result, tuple)
        or len(result) != 2
        or not isinstance(result[0], Architecture)
        or not isinstance(result[1], dict)
    ):
        raise ModelLoadError(
            f"Importer {name!r} must return (Architecture, review_dict)"
        )
    return result
