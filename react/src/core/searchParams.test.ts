import { describe, expect, it } from "vitest";

import { readPositiveInt, withParams } from "./searchParams";

describe("readPositiveInt", () => {
  it("reads positive integers and falls back otherwise", () => {
    const params = new URLSearchParams("page=3&album=0&q=x&size=1.5");
    expect(readPositiveInt(params, "page", 1)).toBe(3);
    expect(readPositiveInt(params, "album")).toBeUndefined();
    expect(readPositiveInt(params, "q", 1)).toBe(1);
    expect(readPositiveInt(params, "size", 1)).toBe(1);
    expect(readPositiveInt(params, "missing", 1)).toBe(1);
  });
});

describe("withParams", () => {
  it("sets values and removes empty ones without changing the original", () => {
    const params = new URLSearchParams("q=old&page=2&album=5");
    const next = withParams(params, { q: "new", page: undefined, album: "" });
    expect(next.toString()).toBe("q=new");
    expect(params.toString()).toBe("q=old&page=2&album=5");
  });
});
