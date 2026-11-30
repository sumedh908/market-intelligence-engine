import { describe, expect, it } from 'vitest';

import { renderMarkdown } from './markdown';

describe('renderMarkdown', () => {
  it('renders headings and emphasis as HTML elements', () => {
    const element = renderMarkdown('# Title\n\nSome **bold** text.');

    expect(element.querySelector('h1')?.textContent).toBe('Title');
    expect(element.querySelector('strong')?.textContent).toBe('bold');
  });

  it('removes script tags and inline event handlers from model output', () => {
    const element = renderMarkdown(
      'Hi <script>window.hacked = 1</script><img src=x onerror="alert(1)">',
    );

    expect(element.querySelector('script')).toBeNull();
    expect(element.querySelector('[onerror]')).toBeNull();
  });

  it('drops javascript: link targets', () => {
    const element = renderMarkdown('[click](javascript:alert(1))');

    const href = element.querySelector('a')?.getAttribute('href') ?? '';
    expect(href.toLowerCase().startsWith('javascript:')).toBe(false);
  });

  it('opens links in a new tab with noopener and noreferrer', () => {
    const element = renderMarkdown('[site](https://example.com)');

    const anchor = element.querySelector('a');
    expect(anchor?.getAttribute('target')).toBe('_blank');
    expect(anchor?.getAttribute('rel')).toBe('noopener noreferrer');
  });

  it('returns an empty container for empty Markdown', () => {
    expect(renderMarkdown('').textContent).toBe('');
  });
});
