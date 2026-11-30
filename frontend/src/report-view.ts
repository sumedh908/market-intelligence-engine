import { UNKNOWN_SOURCE_LABEL } from './constants';
import { createElement } from './dom';
import { renderMarkdown } from './markdown';
import type { Finding, Latency, Report } from './types';

const SAFE_URL_PROTOCOLS: readonly string[] = ['http:', 'https:'];
const EMPTY_FINDINGS_MESSAGE = 'No findings were returned for this topic.';

function toSafeUrl(rawUrl: string | null): string | null {
  if (rawUrl === null) {
    return null;
  }
  try {
    const parsed = new URL(rawUrl);
    return SAFE_URL_PROTOCOLS.includes(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

function renderSource(finding: Finding): HTMLElement {
  const label = finding.documentName ?? finding.sourceUrl ?? UNKNOWN_SOURCE_LABEL;
  const safeUrl = toSafeUrl(finding.sourceUrl);
  if (safeUrl === null) {
    return createElement('span', { className: 'finding-source', text: label });
  }
  return createElement('a', {
    className: 'finding-source',
    text: label,
    attributes: { href: safeUrl, target: '_blank', rel: 'noopener noreferrer' },
  });
}

function renderFinding(finding: Finding): HTMLElement {
  const badge = createElement('span', {
    className: `credibility credibility-${finding.credibilityLabel}`,
    text: finding.credibilityLabel,
  });
  const meta = createElement('p', { className: 'finding-meta' }, [
    renderSource(finding),
    createElement('span', { className: 'finding-date', text: finding.publicationDate }),
  ]);
  return createElement('li', { className: 'finding' }, [
    badge,
    createElement('p', { className: 'finding-claim', text: finding.claim }),
    createElement('blockquote', { className: 'finding-evidence', text: finding.evidenceExcerpt }),
    meta,
  ]);
}

function renderFindings(findings: readonly Finding[]): HTMLElement {
  const heading = createElement('h2', { text: `Findings (${findings.length})` });
  if (findings.length === 0) {
    return createElement('section', { className: 'findings' }, [
      heading,
      createElement('p', { className: 'empty-state', text: EMPTY_FINDINGS_MESSAGE }),
    ]);
  }
  const list = createElement('ul', { className: 'finding-list' }, findings.map(renderFinding));
  return createElement('section', { className: 'findings' }, [heading, list]);
}

function renderCoverageGaps(gaps: readonly string[]): HTMLElement {
  const items = gaps.map((gap) => createElement('li', { text: gap }));
  return createElement('section', { className: 'coverage-gaps', attributes: { role: 'alert' } }, [
    createElement('h2', { text: 'Coverage gaps' }),
    createElement('p', { text: 'Some sources could not be fully consulted:' }),
    createElement('ul', {}, items),
  ]);
}

function renderLatency(latency: Latency): HTMLElement {
  const text =
    `Completed in ${latency.parallelMs} ms ` +
    `(${latency.sequentialEquivalentMs} ms if run sequentially)`;
  return createElement('p', { className: 'latency', text });
}

/**
 * Builds the DOM for a finished analysis.
 *
 * Coverage gaps come first and are styled as an alert, then the Markdown report, the
 * findings list (or an empty state) and the latency summary. All text is inserted as text
 * nodes and the Markdown passes through the sanitiser.
 *
 * @param report - The normalised report to render.
 * @returns A container element ready to attach to the page.
 */
export function renderReport(report: Report): HTMLElement {
  const sections: HTMLElement[] = [];
  if (report.coverageGaps.length > 0) {
    sections.push(renderCoverageGaps(report.coverageGaps));
  }
  sections.push(
    createElement('section', { className: 'report' }, [
      createElement('h2', { text: `Report: ${report.topic}` }),
      renderMarkdown(report.markdownReport),
    ]),
  );
  sections.push(renderFindings(report.findings));
  if (report.latency !== null) {
    sections.push(renderLatency(report.latency));
  }
  return createElement('div', { className: 'report-container' }, sections);
}
