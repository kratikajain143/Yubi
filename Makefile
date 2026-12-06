PYTHON ?= python3
VENV_DIR ?= .venv
VENV_PY := $(VENV_DIR)/bin/python
APP_PORT ?= 8000

.PHONY: help setup build-frontend data run test benchmark docker-build docker-run clean

help:
	@echo "Available targets:"
	@echo "  make run           - Install pinned deps, build frontend, generate sample data, start server"
	@echo "  make test          - Run full unit, integration, edge-case, and invariant test suite"
	@echo "  make benchmark     - Execute reproducible multi-scale benchmark suite (100 to 100k bonds)"
	@echo "  make docker-build  - Build pinned production Docker image"
	@echo "  make clean         - Remove build artifacts and caches"

setup:
	$(PYTHON) -m venv $(VENV_DIR)
	$(VENV_PY) -m pip install --upgrade pip==25.0.1
	$(VENV_PY) -m pip install -r requirements.txt

build-frontend:
	cd frontend && npm ci --no-audit --no-fund && npm run build

data:
	$(VENV_PY) scripts/generate_sample_data.py

run: setup build-frontend data
	@echo "Starting Yubi Bond Pricing Engine (API + Dashboard) at http://localhost:$(APP_PORT)"
	$(VENV_PY) -m uvicorn src.api.app:app --host 0.0.0.0 --port $(APP_PORT)

test:
	$(VENV_PY) -m pytest tests/unit tests/edge_cases tests/invariants tests/integration -v

benchmark:
	$(VENV_PY) benchmarks/run_benchmarks.py

docker-build:
	docker build -t yubi-bond-pricing-engine:1.0.0 .

docker-run: docker-build
	docker run --rm -p $(APP_PORT):8000 yubi-bond-pricing-engine:1.0.0

clean:
	rm -rf .pytest_cache .hypothesis frontend/dist __pycache__
	find src tests -type d -name "__pycache__" -exec rm -rf {} +
