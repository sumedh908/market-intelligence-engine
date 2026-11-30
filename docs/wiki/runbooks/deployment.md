# Deployment

The repository ships a multi-stage `infra/docker/Dockerfile`, `infra/docker/docker-entrypoint.sh`, a `docker-compose.yml` for local runs and a CI workflow. There is no database, so no migrations.

## Environments

| Environment | Notes |
| ----------- | ----- |
| Local dev | `make dev-api` (uvicorn with `--reload`) on port 8000; UI via `make dev-web` on 5173 |
| Local container | `docker compose up --build` (single `api` service; reads optional `apps/api/.env`; host port from `API_HOST_PORT`, default 8000) |
| Container | Image serves API and built UI on port 8000 as non-root user (uid 10001); `FRONTEND_DIST_DIR=/app/web/dist` is set in the image |
| Staging / production | [TBD — fill in after reviewing the hosting setup; no environment, registry or hosting target is defined in the Dockerfile, Compose file, CI or README] |

## Deploy Steps

1. Ensure CI is green (`.github/workflows/ci.yml`: backend ruff/format/mypy/pytest with 90% coverage, frontend typecheck/test/build, Docker build and smoke tests). Path filters skip jobs for untouched apps, so branch protection must require only the `CI gate` job, which always runs and fails if any non-skipped job fails.
2. Build the image from the repository root (the build context):

   ```bash
   make docker-build
   # or: docker build -f infra/docker/Dockerfile -t market-intelligence-engine .
   ```

3. Run it with the required key (optional settings via `-e` or `--env-file`):

   ```bash
   docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY=<your-key> market-intelligence-engine
   ```

4. Constraints to honour wherever it runs:
   - Exactly one container instance and one uvicorn worker (`--workers 1` is set in `infra/docker/docker-entrypoint.sh`; do not raise it, and never scale the Compose `api` service beyond one replica). The arXiv rate limiter is in process memory.
   - Reverse proxy or load balancer timeout above 150 seconds (180 or more recommended); `PIPELINE_TIMEOUT_SECONDS` defaults to 150.
   - Put access control in front of the service: `POST /analyze` has no authentication or rate limiting and each call spends Anthropic credit.
   - Set `CORS_ALLOWED_ORIGINS` if a browser UI on another origin calls the API (`*` is rejected).
5. Optional: set `PATENTSVIEW_API_KEY` to enable patent search.

Container behaviour: the entrypoint exits immediately with a message naming `ANTHROPIC_API_KEY` if it is unset; the image has a `HEALTHCHECK` on `/health` (30s interval, 15s start period).

## Rollback

No rollback tooling exists in the repository. Because the service is stateless, rollback means redeploying the previous image tag. [TBD — fill in after reviewing the image registry and tagging scheme; none is defined in the repo.]

## Post-deploy Checks

- `curl http://<host>:8000/health` returns `{"status":"ok"}`.
- Opening `http://<host>:8000/` shows the web UI.
- Container runs as non-root and the command contains `--workers 1` (CI checks both).
- A test `POST /analyze` with a short topic returns a report (this spends API credit):

  ```bash
  curl -X POST http://<host>:8000/analyze -H "Content-Type: application/json" -d '{"topic": "solid-state batteries"}'
  ```

- Review the report's `coverage_gaps`; a "Patent search unavailable" gap is expected without `PATENTSVIEW_API_KEY`.
