import { client } from "./generated/client.gen";

/** The API is served from the same origin: Vite proxies /api to Django in development. */
export function configureApiClient(): void {
  client.setConfig({ baseUrl: window.location.origin, credentials: "same-origin" });
}
