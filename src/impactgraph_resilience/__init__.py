"""ImpactGraph Resilience: deterministic architecture failure simulation."""

__version__ = "0.2.0"

from .analysis import analyze_architecture
from .diff import diff_architectures
from .loader import load_architecture, load_policies, load_scenario
from .models import Architecture, Scenario, State
from .simulation import SimulationEngine

__all__ = [
    "Architecture", "Scenario", "State", "SimulationEngine",
    "analyze_architecture", "diff_architectures", "load_architecture", "load_scenario", "load_policies",
]
