"""Local, read-only FastAPI interface for the ImpactGraph web workbench."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

from .analysis import analyze_architecture
from .diff import diff_architectures
from .loader import load_architecture
from .models import Architecture, Scenario
from .simulation import SimulationEngine, SimulationError


class DiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: Architecture
    after: Architecture


def create_app(model_path: str | Path) -> FastAPI:
    architecture = load_architecture(model_path)
    app = FastAPI(
        title="ImpactGraph Resilience API",
        version="0.2.0",
        description="Local API for architecture exploration and deterministic failure simulation.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "impactgraph-resilience", "version": "0.2.0"}

    @app.get("/api/v1/architecture")
    def get_architecture() -> dict[str, Any]:
        return architecture.model_dump(mode="json")

    @lru_cache(maxsize=1)
    def analysis_snapshot() -> dict[str, Any]:
        """Compute the immutable model's architecture analysis only once per app instance."""
        return analyze_architecture(architecture)

    @lru_cache(maxsize=1)
    def simulation_engine() -> SimulationEngine:
        """Build the topology index lazily so cyclic models remain inspectable via API."""
        return SimulationEngine(architecture)

    @app.get("/api/v1/analysis")
    def get_analysis() -> dict[str, Any]:
        return analysis_snapshot()

    @app.post("/api/v1/simulate")
    def simulate(payload: Scenario) -> dict[str, Any]:
        try:
            return simulation_engine().run(payload).to_dict()
        except SimulationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/diff")
    def diff(payload: DiffRequest) -> dict[str, Any]:
        try:
            return diff_architectures(payload.before, payload.after)
        except SimulationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/components/{component_id}")
    def get_component(component_id: str) -> dict[str, Any]:
        component = architecture.component_map.get(component_id)
        if component is None:
            raise HTTPException(status_code=404, detail="Component not found")
        consumers = sorted({
            group.consumer for group in architecture.dependency_groups
            if component_id in group.providers
        })
        dependency_groups = [
            group.model_dump(mode="json") for group in architecture.dependency_groups
            if group.consumer == component_id
        ]
        return {
            "component": component.model_dump(mode="json"),
            "consumers": consumers,
            "dependency_groups": dependency_groups,
        }

    return app
