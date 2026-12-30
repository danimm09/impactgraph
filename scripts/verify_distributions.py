#!/usr/bin/env python3
"""Verify the contents and version metadata of built wheel and sdist artifacts."""
from __future__ import annotations

import argparse
import tomllib
from email import message_from_bytes
from pathlib import Path
from tarfile import open as open_tar
from zipfile import ZipFile


REQUIRED_SDIST_ROOT_FILES = (
    "pyproject.toml",
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "CITATION.cff",
    "RELEASE_CHECKLIST_0.3.0a3.md",
)

REQUIRED_PACKAGE_FILES = (
    "impactgraph_resilience/__init__.py",
    "impactgraph_resilience/cli.py",
    "impactgraph_resilience/py.typed",
    "impactgraph_resilience/resources/examples/ecommerce/impactgraph.yaml",
    "impactgraph_resilience/resources/examples/ecommerce/policies/resilience.yaml",
    "impactgraph_resilience/resources/examples/ecommerce/scenarios/payment-provider-outage.yaml",
    "impactgraph_resilience/resources/examples/ecommerce/scenarios/redis-outage.yaml",
    "impactgraph_resilience/resources/schemas/architecture.schema.json",
    "impactgraph_resilience/resources/schemas/resilience.schema.json",
    "impactgraph_resilience/resources/schemas/scenario.schema.json",
)


def verify_wheel(path: Path, expected_version: str) -> None:
    with ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = [item for item in REQUIRED_PACKAGE_FILES if item not in names]
        metadata_paths = [name for name in names if name.endswith(".dist-info/METADATA")]
        if missing:
            raise SystemExit(f"Wheel is missing required package files: {missing}")
        if len(metadata_paths) != 1:
            raise SystemExit(f"Expected one wheel METADATA file, found {len(metadata_paths)}")
        metadata = message_from_bytes(archive.read(metadata_paths[0]))
    if metadata.get("Version") != expected_version:
        raise SystemExit(
            f"Wheel version {metadata.get('Version')!r} does not match {expected_version!r}"
        )


def verify_sdist(path: Path, expected_version: str) -> None:
    with open_tar(path, "r:gz") as archive:
        members = [member for member in archive.getmembers() if member.isfile()]
        names = {member.name for member in members}
        missing = [
            item for item in REQUIRED_PACKAGE_FILES
            if not any(name.endswith(f"/src/{item}") for name in names)
        ]
        metadata_paths = [
            name for name in names
            if name.endswith(".egg-info/PKG-INFO")
        ]
        root_dirs = {name.split("/", 1)[0] for name in names if "/" in name}
        if len(root_dirs) != 1:
            raise SystemExit(
                f"Expected one source-distribution root directory, found {sorted(root_dirs)}"
            )
        root_dir = next(iter(root_dirs))
        project_files = [name for name in names if name == f"{root_dir}/pyproject.toml"]
        missing_docs = [
            item for item in REQUIRED_SDIST_ROOT_FILES
            if f"{root_dir}/{item}" not in names
        ]
        if missing_docs:
            raise SystemExit(
                f"Source distribution is missing required project documentation: {missing_docs}"
            )
        if missing:
            raise SystemExit(f"Source distribution is missing required package files: {missing}")
        if len(metadata_paths) != 1:
            raise SystemExit(
                "Source distribution must contain exactly one src-layout egg-info/PKG-INFO; "
                f"found {metadata_paths}"
            )
        if len(project_files) != 1:
            raise SystemExit(
                "Source distribution must contain its root pyproject.toml; "
                f"found {project_files}"
            )
        metadata_member = archive.extractfile(metadata_paths[0])
        if metadata_member is None:
            raise SystemExit("Could not read PKG-INFO from source distribution")
        metadata = message_from_bytes(metadata_member.read())
    if metadata.get("Version") != expected_version:
        raise SystemExit(
            f"Source distribution version {metadata.get('Version')!r} "
            f"does not match {expected_version!r}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist_dir", nargs="?", type=Path, default=Path("dist"))
    args = parser.parse_args()
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    expected_version = pyproject["project"]["version"]

    wheels = sorted(args.dist_dir.glob("*.whl"))
    sdists = sorted(args.dist_dir.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise SystemExit(
            f"Expected exactly one wheel and one sdist; found {len(wheels)} wheel(s) "
            f"and {len(sdists)} sdist(s)"
        )

    verify_wheel(wheels[0], expected_version)
    verify_sdist(sdists[0], expected_version)
    print(
        f"Verified wheel and source distribution for impactgraph-resilience {expected_version}: "
        f"{len(REQUIRED_PACKAGE_FILES)} required package files each."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
