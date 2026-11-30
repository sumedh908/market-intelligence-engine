import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mountApp } from './app';
import { analyzeTopic } from './api-client';
import { REQUEST_TIMEOUT_MS, TOPIC_MAX_LENGTH } from './constants';
import { jsonResponse, pendingUntilAborted, stubFetch, wireReport } from './test-fixtures';

vi.mock('./api-client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api-client')>();
  return { ...actual, analyzeTopic: vi.fn(actual.analyzeTopic) };
});

function getInput(): HTMLInputElement {
  const input = document.querySelector('input');
  if (input === null) {
    throw new Error('input not found');
  }
  return input;
}

function getButton(): HTMLButtonElement {
  const button = document.querySelector('button');
  if (button === null) {
    throw new Error('button not found');
  }
  return button;
}

function typeTopic(value: string): void {
  const input = getInput();
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

function submit(): void {
  document
    .querySelector('form')
    ?.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
}

function errorText(): string {
  return document.querySelector('.error')?.textContent ?? '';
}

describe('mountApp', () => {
  beforeEach(() => {
    document.body.innerHTML = '<div id="app"></div>';
    const root = document.getElementById('app');
    if (root === null) {
      throw new Error('root missing');
    }
    mountApp(root);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('renders the report, findings and latency after a successful submit', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse(wireReport()));

    typeTopic('  solid-state batteries  ');
    submit();

    await vi.waitFor(() => expect(document.querySelector('.finding')).not.toBeNull());
    expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toStrictEqual({
      topic: 'solid-state batteries',
    });
    expect(document.querySelector('.markdown-body strong')?.textContent).toBe('promising');
    expect(document.querySelector('.credibility-established')).not.toBeNull();
    expect(document.querySelector('.latency')?.textContent).toContain('1200 ms');
    expect(getButton().disabled).toBe(false);
  });

  it('disables submit for an empty or whitespace-only topic', () => {
    expect(getButton().disabled).toBe(true);

    typeTopic('   ');
    expect(getButton().disabled).toBe(true);

    typeTopic('batteries');
    expect(getButton().disabled).toBe(false);
  });

  it('does not call the API when submitted with an empty topic', () => {
    const fetchMock = stubFetch();

    submit();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('limits the input to the shared maximum topic length', () => {
    expect(getInput().maxLength).toBe(TOPIC_MAX_LENGTH);
  });

  it('shows a loading state and locks the form while the request is pending', () => {
    vi.useFakeTimers();
    const fetchMock = stubFetch();
    fetchMock.mockImplementation(pendingUntilAborted);

    typeTopic('batteries');
    submit();

    expect(getButton().disabled).toBe(true);
    expect(getInput().disabled).toBe(true);
    expect(document.querySelector('.status')?.textContent).toContain('Analyzing');
  });

  it('shows coverage gaps prominently when the report has them', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse(wireReport({ coverage_gaps: ['arXiv timed out'] })));

    typeTopic('batteries');
    submit();

    await vi.waitFor(() => expect(document.querySelector('.coverage-gaps')).not.toBeNull());
    expect(document.querySelector('.coverage-gaps')?.textContent).toContain('arXiv timed out');
  });

  it('shows an empty state when the report has zero findings', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValue(jsonResponse(wireReport({ findings: [] })));

    typeTopic('batteries');
    submit();

    await vi.waitFor(() => expect(document.querySelector('.empty-state')).not.toBeNull());
  });

  it.each([
    ['a 422', () => jsonResponse({ detail: [] }, 422), 'rejected that topic'],
    ['a 500', () => jsonResponse({ detail: 'x' }, 500), 'unexpected error'],
  ])(
    'shows a readable message and re-enables the form after %s',
    async (_name, makeResponse, text) => {
      const fetchMock = stubFetch();
      fetchMock.mockResolvedValue(makeResponse());

      typeTopic('batteries');
      submit();

      await vi.waitFor(() => expect(errorText()).toContain(text));
      expect(getInput().disabled).toBe(false);
      expect(getButton().disabled).toBe(false);
      expect(document.querySelector('.finding')).toBeNull();
    },
  );

  it('shows a network error and re-enables the form when fetch rejects', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));

    typeTopic('batteries');
    submit();

    await vi.waitFor(() => expect(errorText()).toContain('Could not reach the server'));
    expect(getInput().disabled).toBe(false);
    expect(getButton().disabled).toBe(false);
  });

  it('re-enables the form and logs when the request code throws unexpectedly', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    vi.mocked(analyzeTopic).mockRejectedValueOnce(new Error('unexpected failure'));

    typeTopic('batteries');
    submit();

    await vi.waitFor(() => expect(consoleError).toHaveBeenCalledTimes(1));
    expect(getInput().disabled).toBe(false);
    expect(getButton().disabled).toBe(false);
    expect(getButton().textContent).toBe('Analyze');
    expect(document.querySelector('.status')?.textContent).toBe('');
    consoleError.mockRestore();
  });

  it('links the label to the topic input', () => {
    const label = document.querySelector('label');

    expect(label?.htmlFor).toBe(getInput().id);
    expect(getInput().id).not.toBe('');
  });

  it('aborts after 180 seconds and shows a timeout message', async () => {
    vi.useFakeTimers();
    const fetchMock = stubFetch();
    fetchMock.mockImplementation(pendingUntilAborted);

    typeTopic('batteries');
    submit();
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS);

    expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
    expect(errorText()).toContain('took too long');
    expect(getInput().disabled).toBe(false);
    expect(getButton().disabled).toBe(false);
  });

  it('clears a previous error when a later request succeeds', async () => {
    const fetchMock = stubFetch();
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: 'x' }, 500));
    fetchMock.mockResolvedValueOnce(jsonResponse(wireReport()));

    typeTopic('batteries');
    submit();
    await vi.waitFor(() => expect(errorText()).not.toBe(''));
    submit();

    await vi.waitFor(() => expect(document.querySelector('.finding')).not.toBeNull());
    expect(errorText()).toBe('');
  });
});
