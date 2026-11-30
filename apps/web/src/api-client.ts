import { parseReport } from './api-parse';
import { API_BASE_URL } from './config';
import { ANALYZE_PATH, REQUEST_TIMEOUT_MS, TOPIC_MAX_LENGTH } from './constants';
import type { AnalyzeResult, ApiErrorKind } from './types';

const HTTP_UNPROCESSABLE_ENTITY = 422;
const HTTP_SERVER_ERROR = 500;
const HTTP_SERVICE_UNAVAILABLE = 503;

const ERROR_MESSAGES: Readonly<Record<ApiErrorKind, string>> = {
  network: 'Could not reach the server. Check your connection and try again.',
  timeout: 'The analysis took too long and was cancelled. Please try again.',
  validation: `The server rejected that topic. Enter between 1 and ${TOPIC_MAX_LENGTH} characters.`,
  server: 'The server hit an unexpected error. Please try again.',
  unavailable: 'The service is temporarily unavailable. Please try again later.',
  invalid_response: 'The server returned a response this page could not understand.',
  http: 'The request failed. Please try again.',
};

/** Options for {@link analyzeTopic}; every field falls back to the app default. */
export interface AnalyzeOptions {
  readonly baseUrl?: string;
  readonly timeoutMs?: number;
}

function failure(kind: ApiErrorKind): AnalyzeResult {
  return { status: 'error', kind, message: ERROR_MESSAGES[kind] };
}

function statusToErrorKind(status: number): ApiErrorKind {
  if (status === HTTP_UNPROCESSABLE_ENTITY) {
    return 'validation';
  }
  if (status === HTTP_SERVICE_UNAVAILABLE) {
    return 'unavailable';
  }
  return status >= HTTP_SERVER_ERROR ? 'server' : 'http';
}

function buildUrl(baseUrl: string): string {
  return `${baseUrl.replace(/\/+$/, '')}${ANALYZE_PATH}`;
}

async function readJsonBody(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

async function toResult(response: Response, topic: string): Promise<AnalyzeResult> {
  if (!response.ok) {
    return failure(statusToErrorKind(response.status));
  }
  const report = parseReport(await readJsonBody(response), topic);
  return report === null ? failure('invalid_response') : { status: 'ok', report };
}

/** Reads the response outside the network/timeout handling so parse bugs are not misreported. */
async function toResultOrInvalid(response: Response, topic: string): Promise<AnalyzeResult> {
  try {
    return await toResult(response, topic);
  } catch (err: unknown) {
    console.error('Unexpected error while reading the analysis response', err);
    return failure('invalid_response');
  }
}

/**
 * Submits a topic to `POST /analyze` and returns a typed result.
 *
 * The request is cancelled with an `AbortController` after `timeoutMs`. Network failures,
 * timeouts, non-2xx statuses and unreadable or unexpectedly unparsable bodies are returned as
 * `status: 'error'` results; this function does not throw for them.
 *
 * @param topic - The already-trimmed topic to analyse.
 * @param options - Optional base URL and timeout overrides.
 * @returns A report on success, otherwise an error kind with a user-readable message.
 * @example
 * const result = await analyzeTopic('solid-state batteries');
 */
export async function analyzeTopic(
  topic: string,
  options: AnalyzeOptions = {},
): Promise<AnalyzeResult> {
  const { baseUrl = API_BASE_URL, timeoutMs = REQUEST_TIMEOUT_MS } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(buildUrl(baseUrl), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ topic }),
        signal: controller.signal,
      });
    } catch {
      // The timer is the only abort source, so an aborted signal means the deadline passed.
      return failure(controller.signal.aborted ? 'timeout' : 'network');
    }
    return await toResultOrInvalid(response, topic);
  } finally {
    clearTimeout(timer);
  }
}
