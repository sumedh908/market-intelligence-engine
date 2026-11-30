import { analyzeTopic } from './api-client';
import { TOPIC_MAX_LENGTH } from './constants';
import { createElement } from './dom';
import { renderReport } from './report-view';
import type { AnalyzeResult, Report } from './types';

const SUBMIT_LABEL = 'Analyze';
const BUSY_LABEL = 'Analyzing...';
const LOADING_MESSAGE = 'Analyzing topic. This can take a couple of minutes.';
const TOPIC_TOO_LONG_MESSAGE = `Topic must be at most ${TOPIC_MAX_LENGTH} characters.`;
const TOPIC_INPUT_ID = 'topic';

interface AppView {
  readonly form: HTMLFormElement;
  readonly input: HTMLInputElement;
  setBusy(isBusy: boolean): void;
  showError(message: string): void;
  showReport(report: Report): void;
  refreshSubmitState(): void;
}

function isTopicSubmittable(rawTopic: string): boolean {
  const length = rawTopic.trim().length;
  return length > 0 && length <= TOPIC_MAX_LENGTH;
}

interface Elements {
  readonly form: HTMLFormElement;
  readonly input: HTMLInputElement;
  readonly button: HTMLButtonElement;
  readonly status: HTMLElement;
  readonly error: HTMLElement;
  readonly results: HTMLElement;
}

function buildElements(): Elements {
  const input = createElement('input', {
    attributes: {
      id: TOPIC_INPUT_ID,
      name: 'topic',
      type: 'text',
      maxlength: String(TOPIC_MAX_LENGTH),
      autocomplete: 'off',
      placeholder: 'e.g. solid-state batteries',
    },
  });
  const label = createElement('label', { text: 'Topic', attributes: { for: TOPIC_INPUT_ID } });
  const button = createElement('button', { text: SUBMIT_LABEL, attributes: { type: 'submit' } });
  return {
    form: createElement('form', {}, [label, input, button]),
    input,
    button,
    status: createElement('p', { className: 'status', attributes: { role: 'status' } }),
    error: createElement('p', { className: 'error', attributes: { role: 'alert' } }),
    results: createElement('div', { className: 'results' }),
  };
}

function createView(root: HTMLElement): AppView {
  const elements = buildElements();
  root.replaceChildren(
    createElement('h1', { text: 'Market Intelligence Engine' }),
    createElement('p', { text: 'Hype vs. Reality: research any technology topic.' }),
    elements.form,
    elements.status,
    elements.error,
    elements.results,
  );
  return bindView(elements);
}

function bindView({ form, input, button, status, error, results }: Elements): AppView {
  let isBusy = false;
  const refreshSubmitState = (): void => {
    button.disabled = isBusy || !isTopicSubmittable(input.value);
  };
  refreshSubmitState();
  return {
    form,
    input,
    refreshSubmitState,
    setBusy(nextBusy: boolean): void {
      isBusy = nextBusy;
      input.disabled = nextBusy;
      button.textContent = nextBusy ? BUSY_LABEL : SUBMIT_LABEL;
      status.textContent = nextBusy ? LOADING_MESSAGE : '';
      refreshSubmitState();
    },
    showError(message: string): void {
      error.textContent = message;
      results.replaceChildren();
    },
    showReport(report: Report): void {
      error.textContent = '';
      results.replaceChildren(renderReport(report));
    },
  };
}

async function submitTopic(view: AppView): Promise<void> {
  const topic = view.input.value.trim();
  if (topic.length > TOPIC_MAX_LENGTH) {
    view.showError(TOPIC_TOO_LONG_MESSAGE);
    return;
  }
  if (topic.length === 0) {
    return;
  }
  view.setBusy(true);
  let result: AnalyzeResult;
  try {
    result = await analyzeTopic(topic);
  } finally {
    view.setBusy(false);
  }
  if (result.status === 'ok') {
    view.showReport(result.report);
  } else {
    view.showError(result.message);
  }
}

/**
 * Mounts the single-page UI (topic form, status, error and results areas) into `root`,
 * replacing any existing children, and wires up its event handlers.
 *
 * @param root - The element that will host the application.
 */
export function mountApp(root: HTMLElement): void {
  const view = createView(root);
  view.input.addEventListener('input', () => view.refreshSubmitState());
  view.form.addEventListener('submit', (event: SubmitEvent) => {
    event.preventDefault();
    submitTopic(view).catch((err: unknown) => {
      console.error('Unexpected error while submitting the topic', err);
    });
  });
}
