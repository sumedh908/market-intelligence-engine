# Academic Search: Overview

## Purpose

Collects the "reality" side: recent arXiv preprints and USPTO patents on the topic. No scraping of marketing material, only research papers and patent filings. Patent search is optional and needs a PatentsView API key.

## User Stories

- As an analyst, I want the five most recent arXiv preprints on a topic with their abstracts.
- As an analyst, I want related patents when a PatentsView key is configured.
- As an analyst, I want a clear note when patents were skipped or failed.

## Acceptance Criteria

- Up to 5 arXiv papers (newest first) and up to 5 patents are returned as findings.
- arXiv requests respect arXiv's limit of one request every three seconds.
- Without `PATENTSVIEW_API_KEY`, or if the patent call fails, the result is still successful and a coverage gap explains the missing source.
- If arXiv fails, an error is returned that still carries any patent findings as partial results.

## Dependencies

- arXiv API and PatentsView PatentSearch API (no Anthropic calls)
- [retry-resilience](../retry-resilience/overview.md)
- Consumed by [research-pipeline](../research-pipeline/overview.md)
