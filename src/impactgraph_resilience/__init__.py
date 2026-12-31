"""ImpactGraph Resilience: deterministic architecture failure simulation."""

from .analysis import analyze_architecture
from .cut_sets import find_minimal_cut_sets
from .diff import diff_architectures
from .loader import load_architecture, load_policies, load_scenario
from .models import Architecture, Scenario, State
from .observability import (
    PrometheusObservationMapping,
    PrometheusObservationReport,
    observe_prometheus_snapshot,
)
from .reliability import (
    ComponentReliabilityProfile,
    MonteCarloReport,
    MonteCarloRequest,
    run_monte_carlo,
)
from .simulation import SimulationEngine
from .temporal import TemporalScenario, TemporalSimulationEngine

__version__ = "0.3.0a3"

__all__ = [
    "Architecture",
    "Scenario",
    "State",
    "SimulationEngine",
    "TemporalScenario",
    "TemporalSimulationEngine",
    "analyze_architecture",
    "diff_architectures",
    "find_minimal_cut_sets",
    "load_architecture",
    "load_scenario",
    "load_policies",
    "PrometheusObservationMapping",
    "PrometheusObservationReport",
    "observe_prometheus_snapshot",
    "ComponentReliabilityProfile",
    "MonteCarloRequest",
    "MonteCarloReport",
    "run_monte_carlo",
]

