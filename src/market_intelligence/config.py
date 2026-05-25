from __future__ import annotations

import os

__all__ = ["MODEL", "SUBAGENT_TIMEOUT_SECONDS", "check_env"]

MODEL = "claude-sonnet-4-6"
SUBAGENT_TIMEOUT_SECONDS: int = int(os.environ.get("SUBAGENT_TIMEOUT_SECONDS", "60"))


def check_env() -> None:
    """Raise RuntimeError early if ANTHROPIC_API_KEY is missing."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set in environment. "
            "Set it or run inside a Claude Code session."
        )
