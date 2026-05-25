from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

__all__ = [
    "CredibilityLabel",
    "FailureType",
    "LatencyMs",
    "Finding",
    "SubagentError",
    "SubagentResult",
    "AnalyzeRequest",
    "AnalysisReport",
]

CredibilityLabel = Literal["established", "contested", "unverified"]
FailureType = Literal["timeout", "api_error", "parse_error"]


class LatencyMs(BaseModel):
    parallel: int
    sequential_equivalent: int


class Finding(BaseModel):
    claim: str
    evidence_excerpt: str
    source_url: str | None = None
    document_name: str | None = None
    publication_date: str = "unknown"
    credibility_label: CredibilityLabel = "unverified"

    @model_validator(mode="after")
    def require_source_or_document(self) -> Finding:
        if self.source_url is None and self.document_name is None:
            raise ValueError("At least one of source_url or document_name must be provided.")
        return self


class SubagentError(BaseModel):
    failure_type: FailureType
    attempted_query: str
    partial_results: list[Finding] = []


class SubagentResult(BaseModel):
    findings: list[Finding] = []
    error: SubagentError | None = None
    duration_ms: int = 0


class AnalyzeRequest(BaseModel):
    topic: str = Field(..., min_length=1)


class AnalysisReport(BaseModel):
    topic: str
    findings: list[Finding] = []
    coverage_gaps: list[str] = []
    latency_ms: LatencyMs
    markdown_report: str = ""
