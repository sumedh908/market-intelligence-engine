# LLM Prompt Evals: Overview

## Purpose

The product relies on two instructions (prompts) sent to Claude: one to search the web for claims
and one to write the report. Changing a prompt or the model can quietly change what comes back. The
prompt evals send fixed inputs to the real model and check the answers against the rules the product
depends on, so a maintainer can spot such a change before merging it.

This is a developer tool. It adds nothing to the CLI, the API or the web UI. Every run calls the
real Anthropic API, **costs money** and can give different results from one run to the next, so it
is started by hand and is not part of the normal tests or CI.

## User Stories

- As a maintainer changing a prompt or the model, I want to know whether the model still follows the
  rules the product depends on.
- As a maintainer reading a failure, I want to tell a prompt problem apart from an outage or a
  rejected request.
- As a contributor, I want the everyday tests to stay free and to run without an API key or network.

## Acceptance Criteria

- Evals run only when someone asks for them; `make test` and CI never call the model.
- A run without an API key stops with a message naming `ANTHROPIC_API_KEY`; cases are not skipped.
- The report-writing (synthesis) eval fails if, for example, a conflicting claim is not labelled
  `contested`, an input claim is dropped or reworded, a listed average appears, or a coverage gap is
  not listed word for word.
- The web search eval fails if the answer is cut off or is not in exactly the requested format.
- A failed case shows every reason and, when the model answered, its unedited answer.
- A case with no answer to check (for example a timeout or rate limit) is reported separately from a
  case where the model broke a rule.

## Limits

The evals do not check whether web findings are true, whether their links support them, or how good
the report reads. See [what is not covered](../../../../apps/api/evals/README.md#what-is-not-covered).

## How to Use

The evals guide is the source for [when to run them](../../../../apps/api/evals/README.md#when-to-run),
[how to run them](../../../../apps/api/evals/README.md#run) and
[what a run costs](../../../../apps/api/evals/README.md#cost).

## Dependencies

- Anthropic API (`ANTHROPIC_API_KEY`), using the same model as the product
- [synthesis](../synthesis/overview.md) and [web-search](../web-search/overview.md), whose prompts
  are under test
- [retry-resilience](../retry-resilience/overview.md): eval requests follow the same retry rules and
  time limit setting
- Domain: [analysis-report](../../domains/analysis-report/business-logic.md) (finding format and
  credibility labels)

How it works: [Technical](technical.md).
