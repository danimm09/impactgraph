from pathlib import Path

import pytest

from impactgraph_resilience.loader import load_architecture

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture

def ecommerce_architecture():
    return load_architecture(ROOT / "examples/ecommerce/impactgraph.yaml")
