/**
 * API base URL from `VITE_API_BASE_URL`. An empty string means same origin (dev uses the Vite
 * proxy, production is served by the backend itself).
 */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? '';
