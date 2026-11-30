import DOMPurify from 'dompurify';
import { marked } from 'marked';

import { createElement } from './dom';

const SAFE_LINK_REL = 'noopener noreferrer';

function hardenLinks(root: ParentNode): void {
  for (const anchor of root.querySelectorAll('a')) {
    anchor.setAttribute('rel', SAFE_LINK_REL);
    anchor.setAttribute('target', '_blank');
  }
}

/**
 * Renders model-generated Markdown into a sanitised DOM element.
 *
 * The Markdown is converted to HTML, then passed through DOMPurify before any node is
 * attached, so scripts, event handlers and `javascript:` URLs never reach the page. Links
 * open in a new tab with `rel="noopener noreferrer"`.
 *
 * @param markdown - Untrusted Markdown text.
 * @returns A `div` containing the sanitised rendering.
 */
export function renderMarkdown(markdown: string): HTMLElement {
  const html = marked.parse(markdown, { async: false, gfm: true });
  const fragment = DOMPurify.sanitize(html, { RETURN_DOM_FRAGMENT: true });
  hardenLinks(fragment);
  return createElement('div', { className: 'markdown-body' }, [fragment]);
}
