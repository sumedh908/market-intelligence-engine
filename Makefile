# Root command entrypoint. Every target delegates to apps/api (uv) or apps/web (npm),
# so the same commands can be run by hand. Run `make` from the repository root.
# Windows: needs GNU make plus Git Bash (or WSL); see CONTRIBUTING.md.

SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

API := uv --directory apps/api
WEB := npm --prefix apps/web
DOCKERFILE := infra/docker/Dockerfile
DOCKER_IMAGE ?= market-intelligence-engine

# Fail early with a clear message when a required tool is not on PATH.
require = @command -v $(1) >/dev/null 2>&1 || { echo "error: '$(1)' is required but not found on PATH" >&2; exit 1; }

.PHONY: help install lint typecheck test build dev-api dev-web docker-build

help: ## List available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

install: ## Install API (uv sync) and web (npm ci) dependencies
	$(call require,uv)
	$(call require,npm)
	$(API) sync
	$(WEB) ci

lint: ## Ruff check and format check on API src and tests
	$(call require,uv)
	$(API) run ruff check src tests
	$(API) run ruff format --check src tests

typecheck: ## mypy --strict on the API and tsc on the web app
	$(call require,uv)
	$(call require,npm)
	$(API) run mypy src tests
	$(WEB) run typecheck

test: ## pytest with coverage gate (pyproject fail_under) and vitest
	$(call require,uv)
	$(call require,npm)
	$(API) run pytest tests/ --cov=src
	$(WEB) test

build: ## Build the web app (tsc + vite)
	$(call require,npm)
	$(WEB) run build

dev-api: ## Run the API with auto-reload on port 8000
	$(call require,uv)
	$(API) run uvicorn market_intelligence.api:app --reload --port 8000

dev-web: ## Run the Vite dev server
	$(call require,npm)
	$(WEB) run dev

docker-build: ## Build the Docker image from the repo root context
	$(call require,docker)
	docker build -f $(DOCKERFILE) -t $(DOCKER_IMAGE) .
