import { describe, expect, it } from 'vitest';

import { renderReport } from './report-view';
import type { Finding, Report } from './types';

function finding(overrides: Partial<Finding> = {}): Finding {
  return {
    claim: 'Claim text',
    evidenceExcerpt: 'Evidence text',
    sourceUrl: 'https://example.com/a',
    documentName: 'Doc A',
    publicationDate: '2026-02-01',
    credibilityLabel: 'contested',
    ...overrides,
  };
}

function report(overrides: Partial<Report> = {}): Report {
  return {
    topic: 'Topic X',
    findings: [finding()],
    coverageGaps: [],
    latency: { parallelMs: 10, sequentialEquivalentMs: 20 },
    markdownReport: '# Heading',
    ...overrides,
  };
}

describe('renderReport', () => {
  it('renders the Markdown, findings with credibility labels and latency', () => {
    const element = renderReport(report());

    expect(element.querySelector('.markdown-body h1')?.textContent).toBe('Heading');
    expect(element.querySelector('.credibility-contested')?.textContent).toBe('contested');
    expect(element.querySelector('.finding-claim')?.textContent).toBe('Claim text');
    expect(element.querySelector('.latency')?.textContent).toContain('10 ms');
    expect(element.querySelector('.latency')?.textContent).toContain('20 ms');
  });

  it('shows coverage gaps in an alert section before the report', () => {
    const element = renderReport(
      report({ coverageGaps: ['arXiv timed out', 'Patents unavailable'] }),
    );

    const gaps = element.querySelector('.coverage-gaps');
    expect(gaps?.getAttribute('role')).toBe('alert');
    expect(
      Array.from(gaps?.querySelectorAll('li') ?? []).map((li) => li.textContent),
    ).toStrictEqual(['arXiv timed out', 'Patents unavailable']);
    expect(element.firstElementChild).toBe(gaps);
  });

  it('omits the coverage gaps section when there are none', () => {
    expect(renderReport(report()).querySelector('.coverage-gaps')).toBeNull();
  });

  it('shows an empty state when there are zero findings', () => {
    const element = renderReport(report({ findings: [] }));

    expect(element.querySelector('.empty-state')?.textContent).toContain('No findings');
    expect(element.querySelector('.finding')).toBeNull();
  });

  it('omits the latency line when latency is unknown', () => {
    expect(renderReport(report({ latency: null })).querySelector('.latency')).toBeNull();
  });

  it('links http(s) sources and renders other schemes as plain text', () => {
    const safe = renderReport(report());
    const unsafe = renderReport(
      report({ findings: [finding({ sourceUrl: 'javascript:alert(1)', documentName: null })] }),
    );

    expect(safe.querySelector('a.finding-source')?.getAttribute('href')).toBe(
      'https://example.com/a',
    );
    expect(unsafe.querySelector('a')).toBeNull();
    expect(unsafe.querySelector('.finding-source')?.textContent).toBe('javascript:alert(1)');
  });

  it('labels a finding without any source as unknown', () => {
    const element = renderReport(
      report({ findings: [finding({ sourceUrl: null, documentName: null })] }),
    );

    expect(element.querySelector('.finding-source')?.textContent).toBe('Unknown source');
  });

  it('inserts claim text as text rather than HTML', () => {
    const element = renderReport(
      report({ findings: [finding({ claim: '<img src=x onerror=alert(1)>' })] }),
    );

    expect(element.querySelector('.finding-claim img')).toBeNull();
    expect(element.querySelector('.finding-claim')?.textContent).toBe(
      '<img src=x onerror=alert(1)>',
    );
  });
});
