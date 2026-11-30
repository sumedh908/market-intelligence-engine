from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from typing import Final, NoReturn

from pydantic import ValidationError

from .agents import coordinator
from .config import ConfigurationError
from .models import TOPIC_MAX_LENGTH, AnalysisReport, AnalyzeRequest

__all__ = ["main"]

logger = logging.getLogger(__name__)

EXIT_FAILURE: Final = 1
LOG_LEVELS: Final = ["DEBUG", "INFO", "WARNING", "ERROR"]
DEFAULT_LOG_LEVEL: Final = "WARNING"
INVALID_TOPIC_MESSAGE: Final = f"topic must be 1 to {TOPIC_MAX_LENGTH} characters (not blank)"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hype vs. Reality Market Intelligence Engine")
    parser.add_argument("topic", help="Technology trend to investigate")
    parser.add_argument(
        "--json",
        action="store_true",
        dest="should_output_json",
        help="Output raw JSON instead of Markdown",
    )
    parser.add_argument("--log-level", default=DEFAULT_LOG_LEVEL, choices=LOG_LEVELS)
    return parser


def _validated_topic(parser: argparse.ArgumentParser, raw_topic: str) -> str:
    """Return the trimmed topic, ending the program with a usage error if it is invalid."""
    try:
        return AnalyzeRequest(topic=raw_topic).topic
    except ValidationError:
        parser.error(INVALID_TOPIC_MESSAGE)


def _fail(message: str) -> NoReturn:
    print(message, file=sys.stderr)
    sys.exit(EXIT_FAILURE)


def _run_pipeline(topic: str) -> AnalysisReport:
    """Run the pipeline, turning any failure into a message on stderr and exit code 1."""
    try:
        return asyncio.run(coordinator.run(topic))
    except ConfigurationError as exc:
        _fail(str(exc))
    except Exception as exc:  # top-level boundary: report cleanly instead of a traceback
        logger.exception("Pipeline failed for topic %r", topic)
        _fail(f"Pipeline failed: {exc}")


def main() -> None:
    """Run the analysis for the topic given on the command line and print the report.

    Exits with code 2 (usage error) for an invalid topic and code 1 when the environment is
    not configured (``ANTHROPIC_API_KEY`` missing) or the pipeline fails.
    """
    parser = _build_parser()
    args = parser.parse_args()
    topic = _validated_topic(parser, args.topic)
    logging.basicConfig(level=args.log_level, stream=sys.stderr)

    report = _run_pipeline(topic)
    if args.should_output_json:
        print(report.model_dump_json(indent=2))
    else:
        print(report.markdown_report)
