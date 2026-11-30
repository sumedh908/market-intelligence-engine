import { vi } from 'vitest';

type FetchMock = ReturnType<typeof vi.fn<typeof fetch>>;

/** Minimal backend finding payload (snake_case wire format). */
export function wireFinding(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    claim: 'Solid-state cells reach 400 Wh/kg',
    evidence_excerpt: 'Lab prototype measured 400 Wh/kg.',
    source_url: 'https://example.com/paper',
    document_name: 'Example Paper',
    publication_date: '2026-01-15',
    credibility_label: 'established',
    ...overrides,
  };
}

/** Minimal backend `AnalysisReport` payload (snake_case wire format). */
export function wireReport(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    topic: 'solid-state batteries',
    findings: [wireFinding()],
    coverage_gaps: [],
    latency_ms: { parallel: 1200, sequential_equivalent: 2100 },
    markdown_report: '# Hype vs. Reality\n\nBatteries are **promising**.',
    ...overrides,
  };
}

/** Builds a JSON `Response` with the given status. */
export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/** Installs a typed `fetch` mock as the global and returns it. */
export function stubFetch(): FetchMock {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

/** A `fetch` implementation that never resolves but rejects when its signal aborts. */
export function pendingUntilAborted(
  _input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  return new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => {
      reject(new DOMException('The operation was aborted.', 'AbortError'));
    });
  });
}
