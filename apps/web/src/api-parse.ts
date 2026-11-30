import { CREDIBILITY_LABELS } from './types';
import type { CredibilityLabel, Finding, Latency, Report } from './types';

const DEFAULT_CREDIBILITY: CredibilityLabel = 'unverified';

type UnknownRecord = Record<string, unknown>;

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function asString(value: unknown, fallback: string): string {
  return typeof value === 'string' ? value : fallback;
}

function asNullableString(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

function isCredibilityLabel(value: unknown): value is CredibilityLabel {
  return CREDIBILITY_LABELS.some((label) => label === value);
}

function parseFinding(raw: unknown): Finding | null {
  if (!isRecord(raw) || typeof raw.claim !== 'string' || raw.claim.trim() === '') {
    return null;
  }
  return {
    claim: raw.claim,
    evidenceExcerpt: asString(raw.evidence_excerpt, ''),
    sourceUrl: asNullableString(raw.source_url),
    documentName: asNullableString(raw.document_name),
    publicationDate: asString(raw.publication_date, ''),
    credibilityLabel: isCredibilityLabel(raw.credibility_label)
      ? raw.credibility_label
      : DEFAULT_CREDIBILITY,
  };
}

function parseLatency(raw: unknown): Latency | null {
  if (!isRecord(raw)) {
    return null;
  }
  const { parallel, sequential_equivalent: sequentialEquivalent } = raw;
  if (!Number.isFinite(parallel) || !Number.isFinite(sequentialEquivalent)) {
    return null;
  }
  return { parallelMs: Number(parallel), sequentialEquivalentMs: Number(sequentialEquivalent) };
}

function parseFindings(raw: unknown): Finding[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.flatMap((item: unknown) => {
    const finding = parseFinding(item);
    return finding === null ? [] : [finding];
  });
}

function parseStringList(raw: unknown): string[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.filter((item: unknown): item is string => typeof item === 'string');
}

/**
 * Converts an untrusted `POST /analyze` response body into a {@link Report}.
 *
 * Missing or malformed optional fields degrade to empty values (no findings, no gaps, no
 * latency) and invalid findings are dropped, so a partially unexpected shape never throws.
 *
 * @param raw - The parsed JSON body.
 * @param requestedTopic - Topic submitted by the user, used when the body omits `topic`.
 * @returns The normalised report, or `null` when the body is not a JSON object.
 */
export function parseReport(raw: unknown, requestedTopic: string): Report | null {
  if (!isRecord(raw)) {
    return null;
  }
  return {
    topic: asString(raw.topic, requestedTopic),
    findings: parseFindings(raw.findings),
    coverageGaps: parseStringList(raw.coverage_gaps),
    latency: parseLatency(raw.latency_ms),
    markdownReport: asString(raw.markdown_report, ''),
  };
}
