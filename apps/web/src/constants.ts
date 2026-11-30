/** Maximum topic length, shared with the backend `TOPIC_MAX_LENGTH`. */
export const TOPIC_MAX_LENGTH = 200;

const MS_PER_SECOND = 1000;

/** Default pipeline deadline (seconds) enforced by the backend; keep in sync with its config. */
export const PIPELINE_TIMEOUT_SECONDS_BACKEND_DEFAULT = 150;

/** Extra seconds the client waits beyond the backend deadline so the server's reply can arrive. */
export const CLIENT_TIMEOUT_MARGIN_SECONDS = 30;

/**
 * Client-side request timeout: the backend pipeline deadline plus a margin, so the client
 * receives the server's report (or its timeout response) instead of aborting first.
 */
export const REQUEST_TIMEOUT_MS =
  (PIPELINE_TIMEOUT_SECONDS_BACKEND_DEFAULT + CLIENT_TIMEOUT_MARGIN_SECONDS) * MS_PER_SECOND;

/** Relative path of the analysis endpoint. */
export const ANALYZE_PATH = '/analyze';

/** Fallback shown when a finding carries neither a document name nor a source URL. */
export const UNKNOWN_SOURCE_LABEL = 'Unknown source';
