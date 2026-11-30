import { afterEach, describe, expect, it, vi } from 'vitest';

import { analyzeTopic } from './api-client';
import { REQUEST_TIMEOUT_MS, TOPIC_MAX_LENGTH } from './constants';
import {
  jsonResponse,
  pendingUntilAborted,
  stubFetch,
  wireFinding,
  wireReport,
} from './test-fixtures';

const TOPIC = 'solid-state batteries';

describe('analyzeTopic', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('posts the topic as JSON and returns the normalised report', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse(wireReport()));

    const result = await analyzeTopic(TOPIC, { baseUrl: 'http://api.test/' });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe('http://api.test/analyze');
    expect(init?.method).toBe('POST');
    expect(init?.body).toBe(JSON.stringify({ topic: TOPIC }));
    expect(result.status).toBe('ok');
    if (result.status === 'ok') {
      expect(result.report.latency).toStrictEqual({
        parallelMs: 1200,
        sequentialEquivalentMs: 2100,
      });
      expect(result.report.findings[0]?.credibilityLabel).toBe('established');
      expect(result.report.findings[0]?.documentName).toBe('Example Paper');
    }
  });

  it('uses a same-origin path when the base URL is empty', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse(wireReport()));

    await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(fetchMock.mock.calls[0]?.[0]).toBe('/analyze');
  });

  it('treats a missing findings field as an empty list without throwing', async () => {
    const fetchMock = stubFetch();
    const { findings: _omitted, ...withoutFindings } = wireReport();
    fetchMock.mockResolvedValue(jsonResponse(withoutFindings));

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result.status).toBe('ok');
    if (result.status === 'ok') {
      expect(result.report.findings).toStrictEqual([]);
    }
  });

  it('defaults missing optional fields and drops malformed findings', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(
      jsonResponse({
        findings: [
          wireFinding({ credibility_label: 'bogus', source_url: null }),
          42,
          { claim: '' },
        ],
        latency_ms: { parallel: 'fast' },
      }),
    );

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result.status).toBe('ok');
    if (result.status === 'ok') {
      expect(result.report.topic).toBe(TOPIC);
      expect(result.report.findings).toHaveLength(1);
      expect(result.report.findings[0]?.credibilityLabel).toBe('unverified');
      expect(result.report.findings[0]?.sourceUrl).toBeNull();
      expect(result.report.coverageGaps).toStrictEqual([]);
      expect(result.report.latency).toBeNull();
      expect(result.report.markdownReport).toBe('');
    }
  });

  it.each([
    [422, 'validation'],
    [500, 'server'],
    [503, 'unavailable'],
    [404, 'http'],
  ])('maps HTTP %i to the %s error kind', async (status, kind) => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse({ detail: 'nope' }, status));

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result.status).toBe('error');
    if (result.status === 'error') {
      expect(result.kind).toBe(kind);
      expect(result.message.length).toBeGreaterThan(0);
    }
  });

  it('returns a network error when fetch rejects', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result).toMatchObject({ status: 'error', kind: 'network' });
  });

  it.each([
    ['a non-JSON body', new Response('<html>oops</html>', { status: 200 })],
    ['a JSON array body', jsonResponse([1, 2, 3])],
  ])('returns invalid_response for %s', async (_name, response) => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(response);

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result).toMatchObject({ status: 'error', kind: 'invalid_response' });
  });

  it('returns invalid_response and logs when reading the response throws unexpectedly', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const response = jsonResponse(wireReport());
    Object.defineProperty(response, 'ok', {
      get(): boolean {
        throw new Error('unexpected parsing failure');
      },
    });
    stubFetch().mockResolvedValue(response);

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result).toMatchObject({ status: 'error', kind: 'invalid_response' });
    expect(consoleError).toHaveBeenCalledTimes(1);
    consoleError.mockRestore();
  });

  it('mentions the shared maximum topic length in the validation message', async () => {
    stubFetch().mockResolvedValue(jsonResponse({ detail: [] }, 422));

    const result = await analyzeTopic(TOPIC, { baseUrl: '' });

    expect(result).toMatchObject({ status: 'error', kind: 'validation' });
    if (result.status === 'error') {
      expect(result.message).toContain(`1 and ${TOPIC_MAX_LENGTH} characters`);
    }
  });

  it('aborts a request still pending after the default timeout', async () => {
    vi.useFakeTimers();
    const fetchMock = stubFetch();
    fetchMock.mockImplementation(pendingUntilAborted);

    const pending = analyzeTopic(TOPIC, { baseUrl: '' });
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS);
    const result = await pending;

    expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
    expect(result).toMatchObject({ status: 'error', kind: 'timeout' });
  });

  it('does not abort a request that settles before the timeout', async () => {
    vi.useFakeTimers();
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse(wireReport()));

    const result = await analyzeTopic(TOPIC, { baseUrl: '', timeoutMs: 1000 });
    await vi.advanceTimersByTimeAsync(5000);

    expect(result.status).toBe('ok');
    expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(false);
  });
});
