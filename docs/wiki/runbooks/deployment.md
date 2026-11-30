# Deployment

The repository ships a multi-stage `Dockerfile`, `docker-entrypoint.sh` and a CI workflow. There is no database, so no migrations.

## Environments

| Environment | Notes |
| ----------- | ----- |
| Local dev | `uv run fastapi dev src/market_intelligence/api.py` on port 8000; UI via `npm run dev` on 5173 |
| Container | Image serves API and built UI on port 8000 as non-root user (uid 10001) |
| Staging / production | [TBD — fill in after reviewing the hosting setup; no environment, registry or hosting target is defined in the Dockerfile, CI or README] |

## Deploy Steps

1. Ensure CI is green (`.github/workflows/ci.yml`: backend ruff/format/mypy/pytest with 90% coverage, frontend typecheck/test/build, Docker build and smoke tests).
2. Build the image:

   ```bash
   docker build -t market-intelligence-engine .
   ```

3. Run it with the required key (optional settings via `-e` or `--env-file`):

   ```bash
   docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY=<your-key> market-intelligence-engine
   ```

4. Constraints to honour wherever it runs:
   - Exactly one container instance and one uvicorn worker (`--workers 1` is set in `docker-entrypoint.sh`; do not raise it). The arXiv rate limiter is in process memory.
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
