/** Credibility classifications the backend can attach to a finding. */
export const CREDIBILITY_LABELS = ['established', 'contested', 'unverified'] as const;

export type CredibilityLabel = (typeof CREDIBILITY_LABELS)[number];

/** A single sourced claim extracted by the research pipeline. */
export interface Finding {
  readonly claim: string;
  readonly evidenceExcerpt: string;
  readonly sourceUrl: string | null;
  readonly documentName: string | null;
  readonly publicationDate: string;
  readonly credibilityLabel: CredibilityLabel;
}

/** Wall-clock versus summed subagent latency, in milliseconds. */
export interface Latency {
  readonly parallelMs: number;
  readonly sequentialEquivalentMs: number;
}

/** Normalised analysis report (camelCase view of the backend's snake_case payload). */
export interface Report {
  readonly topic: string;
  readonly findings: readonly Finding[];
  readonly coverageGaps: readonly string[];
  readonly latency: Latency | null;
  readonly markdownReport: string;
}

/** Categories of failure the UI distinguishes when calling the API. */
export type ApiErrorKind =
  | 'network'
  | 'timeout'
  | 'validation'
  | 'server'
  | 'unavailable'
  | 'invalid_response'
  | 'http';

/** Outcome of an analysis request; expected failures are values, not exceptions. */
export type AnalyzeResult =
  | { readonly status: 'ok'; readonly report: Report }
  | { readonly status: 'error'; readonly kind: ApiErrorKind; readonly message: string };
