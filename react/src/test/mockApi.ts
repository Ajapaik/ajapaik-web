import { vi } from "vitest";

/** Returns the JSON response body, or a `Response`, e.g. for an error status. */
type Handler = (url: URL, request: Request) => unknown;

/**
 * Stubs `fetch` with responses by API path; unknown paths get 404. Returns the requested URLs.
 * Handlers get the request too, e.g. to check its method, headers or body.
 */
export function mockApi(handlers: Record<string, Handler>): URL[] {
  const requests: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(input, init);
      const url = new URL(request.url);
      requests.push(url);
      const handler = handlers[url.pathname];
      if (!handler) {
        return Response.json({ detail: "Not found." }, { status: 404 });
      }
      const result = await handler(url, request);
      return result instanceof Response ? result : Response.json(result);
    }),
  );
  return requests;
}
