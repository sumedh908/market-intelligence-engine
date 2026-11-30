# syntax=docker/dockerfile:1

# Multi-stage image: build the frontend, install the locked Python app, then copy both into a
# slim non-root runtime. Pinned tags keep builds reproducible.

# Declared before the first FROM so both Python stages share one pinned version.
ARG PYTHON_VERSION=3.12.12

# ── Stage 1: build the Vite frontend (Node >= 22.13 required by frontend/package.json) ──────
FROM node:22.20.0-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── Stage 2: install the Python app from uv.lock (runtime dependencies only) ─────────────────
FROM python:${PYTHON_VERSION}-slim-bookworm AS python-build
COPY --from=ghcr.io/astral-sh/uv:0.9.8 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# hatchling validates the readme and license files declared in pyproject.toml at build time.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# ── Stage 3: runtime ─────────────────────────────────────────────────────────────────────────
FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FRONTEND_DIST_DIR=/app/frontend/dist

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY --from=python-build --chown=app:app /app/.venv /app/.venv
COPY --from=frontend-build --chown=app:app /build/frontend/dist /app/frontend/dist
# Strip any CRLF line endings (Windows checkouts) so the shebang resolves, then make it executable.
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
    && chmod 755 /usr/local/bin/docker-entrypoint.sh

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# The entrypoint script checks ANTHROPIC_API_KEY, then execs uvicorn with exactly one worker.
CMD ["docker-entrypoint.sh"]
