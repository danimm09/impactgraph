"""Local, read-only FastAPI interface for the ImpactGraph web workbench.

The built-in server is intended for local use. Remote deployments must sit
behind TLS and a trusted reverse proxy; when explicitly enabled, API routes
also require a bearer token.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from impactgraph_resilience import __version__

from .analysis import analyze_architecture
from .cut_sets import find_minimal_cut_sets
from .diff import diff_architectures
from .loader import load_architecture
from .models import Architecture, Scenario, State
from .observability import (
    MAX_OBSERVATION_TIMESTAMP_MS,
    PrometheusObservationMapping,
    observe_prometheus_snapshot,
)
from .reliability import MonteCarloRequest, run_monte_carlo
from .simulation import SimulationEngine, SimulationError
from .temporal import TemporalScenario, TemporalSimulationEngine

API_VERSION = __version__
MAX_API_BODY_BYTES = 2 * 1024 * 1024
MAX_API_COMPONENTS = 2_500
MAX_API_DEPENDENCY_GROUPS = 10_000
MAX_API_PROVIDER_EDGES = 25_000
MAX_API_FAILURE_DOMAINS = 5_000
MAX_API_SCENARIO_FAULTS = 100
MAX_CONCURRENT_EXPENSIVE_REQUESTS = 2
BODY_READ_TIMEOUT_SECONDS = 10.0
BODY_READ_TOTAL_TIMEOUT_SECONDS = 30.0


class DiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: Architecture
    after: Architecture


class ModelSimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    architecture: Architecture
    scenario: Scenario
    observed_states: dict[str, State] = Field(default_factory=dict, max_length=MAX_API_COMPONENTS)


class MonteCarloSimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    architecture: Architecture
    request: MonteCarloRequest


class PrometheusObservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    architecture: Architecture
    exposition: str = Field(max_length=MAX_API_BODY_BYTES)
    observed_at_ms: int | None = Field(default=None, ge=0, le=MAX_OBSERVATION_TIMESTAMP_MS)
    mapping: PrometheusObservationMapping | None = None


class RequestGuardMiddleware:
    """Bound request body size, body read time, and expensive request concurrency."""

    def __init__(self, app: Callable[..., Awaitable[None]]) -> None:
        self.app = app
        self.active_expensive = 0
        self.lock = asyncio.Lock()

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        expensive = path in {"/api/v1/analysis", "/api/v1/analysis/model", "/api/v1/simulate", "/api/v1/simulate/model", "/api/v1/simulate/temporal", "/api/v1/observations/prometheus", "/api/v1/simulate/monte-carlo", "/api/v1/diff", "/api/v1/cut-sets"}
        if expensive:
            async with self.lock:
                if self.active_expensive >= MAX_CONCURRENT_EXPENSIVE_REQUESTS:
                    response = JSONResponse({"detail": "Too many concurrent analysis requests."}, status_code=429)
                    await response(scope, receive, send)
                    return
                self.active_expensive += 1

        try:
            content_lengths = [
                value for key, value in scope.get("headers", [])
                if key.lower() == b"content-length"
            ]
            if len(content_lengths) > 1:
                response = JSONResponse({"detail": "Multiple Content-Length headers are not allowed."}, status_code=400)
                await response(scope, receive, send)
                return
            declared_length: int | None = None
            if content_lengths:
                raw_length = content_lengths[0]
                if not raw_length.isdigit():
                    response = JSONResponse({"detail": "Invalid Content-Length header."}, status_code=400)
                    await response(scope, receive, send)
                    return
                declared_length = int(raw_length)
                if declared_length > MAX_API_BODY_BYTES:
                    response = JSONResponse({"detail": "Request body exceeds the 2 MiB API limit."}, status_code=413)
                    await response(scope, receive, send)
                    return

            buffered: list[dict[str, Any]] = []
            total = 0
            loop = asyncio.get_running_loop()
            body_deadline = loop.time() + BODY_READ_TOTAL_TIMEOUT_SECONDS
            while True:
                remaining = body_deadline - loop.time()
                if remaining <= 0:
                    response = JSONResponse({"detail": "Total request body read deadline exceeded."}, status_code=408)
                    await response(scope, receive, send)
                    return
                try:
                    message = await asyncio.wait_for(
                        receive(),
                        timeout=min(BODY_READ_TIMEOUT_SECONDS, remaining),
                    )
                except asyncio.TimeoutError:
                    response = JSONResponse(
                        {"detail": "Request body read timed out (idle or total deadline)."},
                        status_code=408,
                    )
                    await response(scope, receive, send)
                    return
                buffered.append(message)
                if message.get("type") == "http.request":
                    total += len(message.get("body", b""))
                    if total > MAX_API_BODY_BYTES:
                        response = JSONResponse({"detail": "Request body exceeds the 2 MiB API limit."}, status_code=413)
                        await response(scope, receive, send)
                        return
                    if not message.get("more_body", False):
                        break
                elif message.get("type") == "http.disconnect":
                    return

            if declared_length is not None and total != declared_length:
                response = JSONResponse(
                    {"detail": "Request body length does not match Content-Length."},
                    status_code=400,
                )
                await response(scope, receive, send)
                return

            replay_index = 0

            async def replay_receive() -> dict[str, Any]:
                nonlocal replay_index
                if replay_index < len(buffered):
                    message = buffered[replay_index]
                    replay_index += 1
                    return message
                return {"type": "http.disconnect"}

            await self.app(scope, replay_receive, send)
        finally:
            if expensive:
                async with self.lock:
                    self.active_expensive = max(0, self.active_expensive - 1)


class BearerTokenMiddleware:
    """Protect API data routes when the operator deliberately enables remote binding."""

    def __init__(self, app: Callable[..., Awaitable[None]], token: str | None) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        path = str(scope.get("path", ""))
        if self.token and scope.get("type") == "http" and path.startswith("/api/v1/") and path != "/api/v1/health":
            headers = {key.lower(): value for key, value in scope.get("headers", [])}
            authorization = headers.get(b"authorization", b"").decode("latin-1")
            supplied = authorization[7:] if authorization.lower().startswith("bearer ") else ""
            if not secrets.compare_digest(supplied, self.token):
                response = JSONResponse({"detail": "Missing or invalid bearer token."}, status_code=401,
                                        headers={"WWW-Authenticate": "Bearer"})
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _architecture_cache_key(architecture: Architecture) -> str:
    """Canonical serialized model key used by the bounded draft caches."""
    return json.dumps(
        architecture.model_dump(mode="json", exclude_none=False),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


@lru_cache(maxsize=8)
def _cached_draft_analysis(architecture_json: str) -> dict[str, Any]:
    architecture = Architecture.model_validate_json(architecture_json)
    return analyze_architecture(architecture)


@lru_cache(maxsize=8)
def _cached_draft_simulation_engine(architecture_json: str) -> SimulationEngine:
    architecture = Architecture.model_validate_json(architecture_json)
    return SimulationEngine(architecture)


def _check_architecture_limits(architecture: Architecture, *, label: str = "Architecture") -> None:
    component_count = len(architecture.components)
    group_count = len(architecture.dependency_groups)
    edge_count = sum(len(group.providers) for group in architecture.dependency_groups)
    if component_count > MAX_API_COMPONENTS:
        raise HTTPException(status_code=413, detail=f"{label} exceeds the API component limit ({MAX_API_COMPONENTS}).")
    if group_count > MAX_API_DEPENDENCY_GROUPS:
        raise HTTPException(status_code=413, detail=f"{label} exceeds the API dependency-group limit ({MAX_API_DEPENDENCY_GROUPS}).")
    if edge_count > MAX_API_PROVIDER_EDGES:
        raise HTTPException(status_code=413, detail=f"{label} exceeds the API provider-edge limit ({MAX_API_PROVIDER_EDGES}).")
    if len(architecture.failure_domains) > MAX_API_FAILURE_DOMAINS:
        raise HTTPException(status_code=413, detail=f"{label} exceeds the API failure-domain limit ({MAX_API_FAILURE_DOMAINS}).")


def create_app(model_path: str | Path, *, api_token: str | None = None) -> FastAPI:
    architecture = load_architecture(model_path)
    _check_architecture_limits(architecture)
    if api_token is not None and len(api_token) < 32:
        raise ValueError("Remote API token must contain at least 32 characters")

    app = FastAPI(
        title="ImpactGraph Resilience API",
        version=API_VERSION,
        description="Local API for architecture exploration and deterministic failure simulation.",
        docs_url=None if api_token else "/docs",
        redoc_url=None,
        openapi_url=None if api_token else "/openapi.json",
    )
    app.add_middleware(RequestGuardMiddleware)
    app.add_middleware(BearerTokenMiddleware, token=api_token)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
        max_age=600,
    )

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "impactgraph-resilience", "version": API_VERSION}

    @lru_cache(maxsize=1)
    def analysis_snapshot() -> dict[str, Any]:
        return analyze_architecture(architecture)

    @lru_cache(maxsize=1)
    def simulation_engine() -> SimulationEngine:
        return SimulationEngine(architecture)

    @app.get("/api/v1/architecture")
    def get_architecture() -> dict[str, Any]:
        return architecture.model_dump(mode="json")

    @app.get("/api/v1/analysis")
    def get_analysis() -> dict[str, Any]:
        return analysis_snapshot()

    @app.post("/api/v1/analysis/model")
    def analyze_model(payload: Architecture) -> dict[str, Any]:
        _check_architecture_limits(payload, label="Submitted architecture")
        try:
            return _cached_draft_analysis(_architecture_cache_key(payload))
        except (SimulationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/simulate/model")
    def simulate_model(payload: ModelSimulationRequest) -> dict[str, Any]:
        _check_architecture_limits(payload.architecture, label="Submitted architecture")
        if len(payload.scenario.faults) > MAX_API_SCENARIO_FAULTS:
            raise HTTPException(status_code=413, detail=f"Scenario exceeds {MAX_API_SCENARIO_FAULTS} faults.")
        try:
            engine = _cached_draft_simulation_engine(_architecture_cache_key(payload.architecture))
            return engine.run(payload.scenario, initial_states=payload.observed_states).to_dict()
        except SimulationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/simulate")
    def simulate(payload: Scenario) -> dict[str, Any]:
        if len(payload.faults) > MAX_API_SCENARIO_FAULTS:
            raise HTTPException(status_code=413, detail=f"Scenario exceeds {MAX_API_SCENARIO_FAULTS} faults.")
        try:
            return simulation_engine().run(payload).to_dict()
        except SimulationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/simulate/monte-carlo")
    def simulate_monte_carlo(payload: MonteCarloSimulationRequest) -> dict[str, Any]:
        _check_architecture_limits(payload.architecture, label="Submitted architecture")
        try:
            report = run_monte_carlo(payload.architecture, payload.request)
            return report.model_dump(mode="json")
        except SimulationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/observations/prometheus")
    def observe_prometheus(payload: PrometheusObservationRequest) -> dict[str, Any]:
        _check_architecture_limits(payload.architecture, label="Submitted architecture")
        observed_at_ms = payload.observed_at_ms
        if observed_at_ms is None:
            observed_at_ms = time.time_ns() // 1_000_000
        try:
            report = observe_prometheus_snapshot(
                payload.architecture,
                payload.exposition,
                observed_at_ms=observed_at_ms,
                mapping=payload.mapping,
            )
            return report.model_dump(mode="json")
        except (ValueError, SimulationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/simulate/temporal")
    def simulate_temporal(payload: TemporalScenario) -> dict[str, Any]:
        try:
            return TemporalSimulationEngine(architecture).run(payload).to_dict()
        except SimulationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/cut-sets")
    def cut_sets(
        max_order: int = 3,
        max_scenarios: int = 2_000,
        max_combinations: int = 20_000,
    ) -> dict[str, Any]:
        if not 1 <= max_order <= 4:
            raise HTTPException(status_code=422, detail="max_order must be between 1 and 4 for the API.")
        if not 1 <= max_scenarios <= 5_000:
            raise HTTPException(status_code=422, detail="max_scenarios must be between 1 and 5000.")
        if not 1 <= max_combinations <= 50_000:
            raise HTTPException(status_code=422, detail="max_combinations must be between 1 and 50000.")
        try:
            return find_minimal_cut_sets(
                architecture, max_order=max_order, max_scenarios=max_scenarios,
                max_combinations=max_combinations,
            )
        except (SimulationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/diff")
    def diff(payload: DiffRequest) -> dict[str, Any]:
        _check_architecture_limits(payload.before, label="Baseline architecture")
        _check_architecture_limits(payload.after, label="Proposed architecture")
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
