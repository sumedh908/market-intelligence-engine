#!/bin/sh
# Container entrypoint: fail fast on missing configuration, then start the API server.
set -eu

: "${ANTHROPIC_API_KEY:?ANTHROPIC_API_KEY is not set. Start the container with -e ANTHROPIC_API_KEY=... or --env-file .env}"

# Exactly one worker: the arXiv rate limiter lives in process memory, so more workers would
# multiply the request rate and break arXiv's one-request-per-three-seconds terms of use.
# `exec` keeps uvicorn as PID 1 so it receives container stop signals.
exec uvicorn market_intelligence.api:app --host 0.0.0.0 --port 8000 --workers 1
