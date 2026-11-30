from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "TOPIC_MAX_LENGTH",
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
FailureType = Literal["timeout", "api_error", "parse_error", "network_error", "rate_limited"]

# Single source of truth for the topic length limit, reused by the API and frontend.
TOPIC_MAX_LENGTH = 200


class LatencyMs(BaseModel):
    """Pipeline timings in milliseconds: actual wall-clock vs. the sum of subagent durations."""

    parallel: int
    sequential_equivalent: int


class Finding(BaseModel):
    """A sourced claim; at least one of ``source_url`` or ``document_name`` must be set."""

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
    """A captured subagent failure, with any findings gathered before it occurred."""

    failure_type: FailureType
    attempted_query: str
    partial_results: list[Finding] = []


class SubagentResult(BaseModel):
    """Outcome of one subagent run: its findings, an optional error, and its duration in ms."""

    findings: list[Finding] = []
    error: SubagentError | None = None
    duration_ms: int = 0


class AnalyzeRequest(BaseModel):
    """Request body for analysis; the topic is stripped, then length-checked (1..200)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    topic: str = Field(..., min_length=1, max_length=TOPIC_MAX_LENGTH)


class AnalysisReport(BaseModel):
    """Final pipeline output: findings, coverage gaps, latency and the Markdown report."""

    topic: str
    findings: list[Finding] = []
    coverage_gaps: list[str] = []
    latency_ms: LatencyMs
    markdown_report: str = ""
