"""Bounded Monte Carlo availability estimates for explicit component profiles."""
from __future__ import annotations

import math
import random
import re

from pydantic import Field, field_validator, model_validator

from .models import Architecture, Scenario, State, StrictModel
from .simulation import SimulationEngine, SimulationError

MAX_MONTE_CARLO_TRIALS = 500
MAX_MONTE_CARLO_SAMPLE_STEPS = 50_000
MAX_MONTE_CARLO_COMPONENT_SAMPLE_WORK = 2_000_000
MAX_MONTE_CARLO_PROFILES = 2_000
MAX_MONTE_CARLO_SYSTEM_COMPONENTS = 10_000


class ComponentReliabilityProfile(StrictModel):
    component_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    failure_rate_per_hour: float = Field(ge=0, le=10_000)
    repair_time_hours: float = Field(gt=0, le=8_760)

    @field_validator("failure_rate_per_hour", "repair_time_hours")
    @classmethod
    def validate_finite_values(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Reliability profile values must be finite.")
        return value


class MonteCarloRequest(StrictModel):
    version: int = Field(default=1, ge=1, le=1)
    horizon_hours: float = Field(default=24, gt=0, le=8_760)
    sample_interval_minutes: int = Field(default=5, ge=1, le=60)
    trials: int = Field(default=100, ge=2, le=MAX_MONTE_CARLO_TRIALS)
    seed: int = Field(default=1, ge=0, le=4_294_967_295)
    profiles: list[ComponentReliabilityProfile] = Field(default_factory=list, max_length=MAX_MONTE_CARLO_PROFILES)
    system_component_ids: list[str] = Field(default_factory=list, max_length=MAX_MONTE_CARLO_SYSTEM_COMPONENTS)

    @field_validator("horizon_hours")
    @classmethod
    def validate_finite_horizon(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("horizon_hours must be finite")
        return value

    @model_validator(mode="after")
    def validate_unique_profiles_and_system_ids(self) -> MonteCarloRequest:
        profile_ids = [profile.component_id for profile in self.profiles]
        if len(profile_ids) != len(set(profile_ids)):
            raise ValueError("Reliability profiles must have unique component IDs.")
        normalized_system_ids = [component_id.strip() for component_id in self.system_component_ids]
        if any(not component_id for component_id in normalized_system_ids):
            raise ValueError("System component IDs must not be blank.")
        if any(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", component_id) is None for component_id in normalized_system_ids):
            raise ValueError("System component IDs must use the architecture identifier character set.")
        if len(normalized_system_ids) != len(set(normalized_system_ids)):
            raise ValueError("System component IDs must be unique after whitespace normalization.")
        object.__setattr__(self, "system_component_ids", normalized_system_ids)
        return self


class AvailabilityDistribution(StrictModel):
    mean: float
    p05: float
    p50: float
    p95: float
    degraded_fraction: float
    unavailable_fraction: float


class MonteCarloSummary(StrictModel):
    horizon_hours: float
    sample_interval_minutes: int
    trials: int
    samples_per_trial: int
    total_sample_steps: int
    system_component_ids: list[str]
    modeled_component_count: int
    unmodeled_components: list[str]


class MonteCarloReport(StrictModel):
    version: int = 1
    seed: int
    summary: MonteCarloSummary
    system_availability: float
    system_availability_ci95: dict[str, float]
    components: dict[str, AvailabilityDistribution]
    warnings: list[str]


def _quantile(values: list[float], probability: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    fraction = position - low
    return ordered[low] * (1 - fraction) + ordered[high] * fraction


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _confidence_interval(values: list[float]) -> dict[str, float]:
    if len(values) <= 1:
        value = values[0] if values else 0.0
        return {"lower": value, "upper": value}
    mean = _mean(values)
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    margin = 1.96 * math.sqrt(variance / len(values))
    return {"lower": max(0.0, mean - margin), "upper": min(1.0, mean + margin)}


def run_monte_carlo(
    architecture: Architecture,
    request: MonteCarloRequest,
) -> MonteCarloReport:
    """Estimate time availability using independent exponential fail/repair transitions.

    This is a reproducible discrete-time Monte Carlo model. It propagates each
    sample through the existing dependency policy engine. It does not model
    continuous event scheduling, performance, common-cause correlation, or
    real-world failure distributions beyond the supplied exponential rates.
    """
    component_ids = {component.id for component in architecture.components}
    if not component_ids:
        raise SimulationError("Monte Carlo simulation requires at least one component.")

    profiles: dict[str, ComponentReliabilityProfile] = {
        profile.component_id: profile for profile in request.profiles
    }
    unknown_profiles = sorted(set(profiles) - component_ids)
    if unknown_profiles:
        raise SimulationError(
            "Reliability profiles reference unknown component(s): " + ", ".join(unknown_profiles)
        )

    system_ids = request.system_component_ids or sorted(
        component.id for component in architecture.components
        if component.criticality == "critical"
    )
    if not system_ids:
        system_ids = sorted(component_ids)
    unknown_system_ids = sorted(set(system_ids) - component_ids)
    if unknown_system_ids:
        raise SimulationError(
            "System availability references unknown component(s): " + ", ".join(unknown_system_ids)
        )

    interval_hours = request.sample_interval_minutes / 60.0
    samples_per_trial = math.ceil(request.horizon_hours / interval_hours)
    total_steps = samples_per_trial * request.trials
    if total_steps > MAX_MONTE_CARLO_SAMPLE_STEPS:
        raise SimulationError(
            f"Monte Carlo request exceeds {MAX_MONTE_CARLO_SAMPLE_STEPS} total sample steps."
        )
    work_units = total_steps * len(component_ids)
    if work_units > MAX_MONTE_CARLO_COMPONENT_SAMPLE_WORK:
        raise SimulationError(
            "Monte Carlo request exceeds "
            f"{MAX_MONTE_CARLO_COMPONENT_SAMPLE_WORK} component-sample work units."
        )

    rng = random.Random(request.seed)
    engine = SimulationEngine(architecture)
    empty_scenario = Scenario.model_validate({"scenario": {"id": "monte-carlo-sample"}, "faults": []})
    model_states = {
        component.id: State(component.initial_state) for component in architecture.components
    }
    component_trial_availability: dict[str, list[float]] = {component_id: [] for component_id in component_ids}
    component_trial_degraded: dict[str, list[float]] = {component_id: [] for component_id in component_ids}
    component_trial_unavailable: dict[str, list[float]] = {component_id: [] for component_id in component_ids}
    system_trial_availability: list[float] = []

    for _trial in range(request.trials):
        raw_states = dict(model_states)
        available_hours = {component_id: 0.0 for component_id in component_ids}
        degraded_hours = {component_id: 0.0 for component_id in component_ids}
        unavailable_hours = {component_id: 0.0 for component_id in component_ids}
        system_available_hours = 0.0

        for sample_index in range(samples_per_trial):
            elapsed_hours = sample_index * interval_hours
            delta_hours = min(interval_hours, request.horizon_hours - elapsed_hours)

            # The current state applies throughout this interval. Propagate and
            # account for it before applying transitions at the interval end.
            result = engine.run(empty_scenario, initial_states=raw_states)
            propagated_states = {
                component_id: State(state)
                for component_id, state in result.states.items()
            }
            for component_id, state in propagated_states.items():
                if state == State.UNAVAILABLE:
                    unavailable_hours[component_id] += delta_hours
                else:
                    available_hours[component_id] += delta_hours
                if state == State.DEGRADED:
                    degraded_hours[component_id] += delta_hours
            if all(propagated_states[component_id] != State.UNAVAILABLE for component_id in system_ids):
                system_available_hours += delta_hours

            # A transition at the end of this interval determines the next
            # sample's starting state. No transition after the horizon is used.
            if sample_index + 1 < samples_per_trial:
                for component_id, profile in profiles.items():
                    current = raw_states[component_id]
                    failure_probability = -math.expm1(-profile.failure_rate_per_hour * delta_hours)
                    repair_probability = -math.expm1(-delta_hours / profile.repair_time_hours)
                    if current == State.UNAVAILABLE:
                        if rng.random() < repair_probability:
                            raw_states[component_id] = State.HEALTHY
                    elif current == State.DEGRADED:
                        draw = rng.random()
                        if draw < repair_probability:
                            raw_states[component_id] = State.HEALTHY
                        elif draw < repair_probability + (1 - repair_probability) * failure_probability:
                            raw_states[component_id] = State.UNAVAILABLE
                    elif rng.random() < failure_probability:
                        raw_states[component_id] = State.UNAVAILABLE

        system_trial_availability.append(
            min(1.0, system_available_hours / request.horizon_hours)
        )
        for component_id in component_ids:
            component_trial_availability[component_id].append(
                min(1.0, available_hours[component_id] / request.horizon_hours)
            )
            component_trial_degraded[component_id].append(
                min(1.0, degraded_hours[component_id] / request.horizon_hours)
            )
            component_trial_unavailable[component_id].append(
                min(1.0, unavailable_hours[component_id] / request.horizon_hours)
            )

    component_results = {
        component_id: AvailabilityDistribution(
            mean=_mean(component_trial_availability[component_id]),
            p05=_quantile(component_trial_availability[component_id], 0.05),
            p50=_quantile(component_trial_availability[component_id], 0.50),
            p95=_quantile(component_trial_availability[component_id], 0.95),
            degraded_fraction=_mean(component_trial_degraded[component_id]),
            unavailable_fraction=_mean(component_trial_unavailable[component_id]),
        )
        for component_id in sorted(component_ids)
    }
    unmodeled = sorted(component_ids - set(profiles))
    warnings = [
        "Estimates use independent exponential failure and repair transitions with the supplied per-component rates and repair times.",
        "The model uses a fixed discrete sampling interval; events between samples are not represented exactly.",
        "Dependency policies propagate each sampled component state, but common-cause failures, latency, throughput, capacity, queues, retries and circuit breakers are not modeled.",
        "Unprofiled components receive no stochastic failure or repair transitions; they retain their declared initial state.",
        "A component counts as available unless its propagated state is UNAVAILABLE. DEGRADED states remain available for this availability metric.",
        "The confidence interval is a normal approximation across independent trial-level availability estimates.",
    ]
    if unmodeled:
        warnings.append("Components without reliability profiles: " + ", ".join(unmodeled))
    if request.trials < 30:
        warnings.append("Fewer than 30 trials were requested; the normal-approximation confidence interval may be unstable.")

    return MonteCarloReport(
        seed=request.seed,
        summary=MonteCarloSummary(
            horizon_hours=request.horizon_hours,
            sample_interval_minutes=request.sample_interval_minutes,
            trials=request.trials,
            samples_per_trial=samples_per_trial,
            total_sample_steps=total_steps,
            system_component_ids=system_ids,
            modeled_component_count=len(profiles),
            unmodeled_components=unmodeled,
        ),
        system_availability=_mean(system_trial_availability),
        system_availability_ci95=_confidence_interval(system_trial_availability),
        components=component_results,
        warnings=warnings,
    )
