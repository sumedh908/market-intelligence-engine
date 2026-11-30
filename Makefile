# Root command entrypoint. Every target delegates to apps/api (uv), apps/web (npm) or a script
# in the root package.json, so the same commands can be run by hand. Run `make` from the
# repository root.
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

.PHONY: help install hooks lint lint-api lint-web format typecheck test eval build dev-api \
	dev-web docker-build

help: ## List available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

install: ## Install API (uv sync) and web (npm ci) dependencies and the git hooks
	$(call require,uv)
	$(call require,npm)
	$(API) sync
	$(WEB) ci
	npm ci

hooks: ## Install the git hooks (Lefthook)
	$(call require,npm)
	npm ci

lint: lint-api lint-web ## Check lint and formatting of both apps

lint-api: ## Ruff check and format check on API src, tests and evals
	$(call require,uv)
	$(call require,npm)
	npm run lint:api

lint-web: ## ESLint and Prettier check on the web app
	$(call require,npm)
	npm run lint:web

format: ## Apply lint fixes and formatting to both apps
	$(call require,uv)
	$(call require,npm)
	npm run format

typecheck: ## mypy --strict on the API and tsc on the web app
	$(call require,uv)
	$(call require,npm)
	$(API) run mypy src tests evals
	$(WEB) run typecheck

test: ## pytest with coverage gate (pyproject fail_under) and vitest
	$(call require,uv)
	$(call require,npm)
	$(API) run pytest tests/ --cov=src
	$(WEB) test

# K reaches the shell as an environment variable, so a multi-word expression stays one argument.
# pytest exits non-zero when nothing is collected (code 5), which fails the target.
eval: ## Run live prompt evals (billed API calls); K=<expression> narrows the selection
	$(call require,uv)
	$(API) run pytest evals/ -m eval $${K:+-k "$$K"}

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
