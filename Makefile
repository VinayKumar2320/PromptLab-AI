.PHONY: setup dev backend frontend test test-backend test-frontend lint benchmark build docker-up docker-down stop clean

PYTHON ?= python3.12
VENV ?= .venv
BIN := $(VENV)/bin

setup:
	@echo "Setting up PromptLab AI..."
	@if [ ! -d "$(VENV)" ]; then $(PYTHON) -m venv $(VENV); fi
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e ".[dev]"
	cd frontend && npm install
	@echo "Done! Run 'make dev' to start PromptLab AI."

dev:
	@echo "Starting PromptLab AI (backend on :8000, frontend on :5173)..."
	@trap 'kill 0' INT TERM; \
		($(BIN)/uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000) & \
		(cd frontend && npm run dev) & \
		wait

backend:
	$(BIN)/uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

frontend:
	cd frontend && npm run dev

test: test-backend test-frontend

test-backend:
	$(BIN)/pytest backend/tests --cov=backend/app --cov-report=term-missing --cov-report=xml:coverage.xml

test-frontend:
	cd frontend && npm test -- --run

lint:
	$(BIN)/ruff check backend sdk cli scripts
	cd frontend && npm run lint

benchmark:
	$(BIN)/python scripts/run_benchmarks.py

build:
	cd frontend && npm run build

docker-up:
	docker compose up --build

docker-down:
	docker compose down

stop:
	@pkill -f "uvicorn backend.app.main:app" || true
	@pkill -f "vite" || true

clean:
	rm -rf .pytest_cache .ruff_cache htmlcov coverage.xml .coverage frontend/dist
