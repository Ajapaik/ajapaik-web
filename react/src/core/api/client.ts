import { client } from "./generated/client.gen";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/** Django's CSRF token, from the cookie that `/api/v2/me/` sets. */
function csrfToken(): string | undefined {
  return document.cookie
    .split("; ")
    .find((cookie) => cookie.startsWith("csrftoken="))
    ?.slice("csrftoken=".length);
}

/** The API is served from the same origin: Vite proxies /api to Django in development. */
export function configureApiClient(): void {
  client.setConfig({ baseUrl: window.location.origin, credentials: "same-origin" });
  // The v2 API requires the CSRF token on every write, as Django's session authentication does.
  client.interceptors.request.use((request) => {
    const token = csrfToken();
    if (token && !SAFE_METHODS.has(request.method)) {
      request.headers.set("X-CSRFToken", token);
    }
    return request;
  });
}
