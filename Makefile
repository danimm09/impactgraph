PYTHON ?= python

.PHONY: install test lint format schema-check benchmark demo cut-sets web-install web-test web-dev web-build

install:
	uv sync --extra web --extra dev

test:
	uv run pytest --cov=impactgraph_resilience --cov-report=term-missing --cov-fail-under=75

lint:
	uv run ruff check src tests

format:
	uv run ruff format src tests

schema-check:
	uv run python scripts/generate_schemas.py --check

benchmark:
	PYTHONPATH=src $(PYTHON) benchmarks/propagation.py --sizes 100,300 --runs 3

cut-sets:
	uv run impactgraph cut-sets --model examples/ecommerce/impactgraph.yaml --max-order 3 --max-scenarios 2000 --format markdown --output cut-sets.md

demo:
	uv run impactgraph validate examples/ecommerce/impactgraph.yaml
	uv run impactgraph analyze --model examples/ecommerce/impactgraph.yaml
	uv run impactgraph simulate --model examples/ecommerce/impactgraph.yaml --scenario examples/ecommerce/scenarios/payment-provider-outage.yaml

web-install:
	cd web && npm install

web-test:
	cd web && npm run test

web-dev:
	cd web && npm run dev

web-build:
	cd web && npm run build
