import { vi } from "vitest";

type Handler = (url: URL) => unknown;

/** Stubs `fetch` with JSON responses by API path; unknown paths get 404. Returns the requested URLs. */
export function mockApi(handlers: Record<string, Handler>): URL[] {
  const requests: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      requests.push(url);
      const handler = handlers[url.pathname];
      if (!handler) {
        return Response.json({ detail: "Not found." }, { status: 404 });
      }
      return Response.json(handler(url));
    }),
  );
  return requests;
}
