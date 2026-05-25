from __future__ import annotations

from fastapi import FastAPI

from .agents import coordinator
from .models import AnalysisReport, AnalyzeRequest

__all__ = ["app"]

app = FastAPI(title="Market Intelligence Engine", version="0.1.0")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/analyze", response_model=AnalysisReport)
async def analyze(request: AnalyzeRequest) -> AnalysisReport:
    return await coordinator.run(request.topic)
