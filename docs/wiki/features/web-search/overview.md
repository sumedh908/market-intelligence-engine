# Web Search: Overview

## Purpose

Collects the "hype" side of the story: recent claims, news and marketing statements about the topic, found by Claude using its built-in web search tool. Each claim comes with an evidence excerpt, a source link, a date and a first-pass credibility label.

## User Stories

- As an analyst, I want recent public claims about a technology with links to where they were made.
- As an analyst, I want partial results kept when the model's answer is cut off.

## Acceptance Criteria

- Findings are returned as `Finding` objects with a source URL.
- Invalid findings from the model are dropped (and counted in a log warning), valid ones kept.
- Timeouts, rate limits, network and API errors, and unparseable output are returned as a `SubagentError` and never raised.
- An incomplete response (token limit or paused turn not finished) is reported as a `parse_error` with the parseable findings kept as partial results.

## Dependencies

- Anthropic API (`ANTHROPIC_API_KEY`), model `claude-sonnet-4-6`
- [retry-resilience](../retry-resilience/overview.md) for retries and timeouts
- Consumed by [research-pipeline](../research-pipeline/overview.md)
