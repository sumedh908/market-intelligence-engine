from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from .agents import coordinator
from .config import check_env
from .models import AnalysisReport

__all__ = ["main"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Hype vs. Reality Market Intelligence Engine")
    parser.add_argument("topic", help="Technology trend to investigate")
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output raw JSON instead of Markdown",
    )
    parser.add_argument(
        "--log-level",
        default="WARNING",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    args = parser.parse_args()

    if not args.topic.strip():
        parser.error("topic cannot be empty")

    logging.basicConfig(level=args.log_level, stream=sys.stderr)

    try:
        check_env()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    try:
        report: AnalysisReport = asyncio.run(coordinator.run(args.topic))
    except Exception as exc:
        print(f"Pipeline failed: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.as_json:
        print(report.model_dump_json(indent=2))
    else:
        print(report.markdown_report)
