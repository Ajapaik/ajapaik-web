import { describe, expect, it } from "vitest";

import { containedSize, iiifImageUrl } from "./iiif";

describe("iiifImageUrl", () => {
  it("asks for an image that fits the size, with the version for cache busting", () => {
    const media = { iiif_service_url: "/iiif/3/7", version: "f1i0r90" };
    expect(iiifImageUrl(media, 400)).toBe("/iiif/3/7/full/!400,400/0/default.jpg?v=f1i0r90");
  });

  it("asks for the full image without a version when there is none", () => {
    expect(iiifImageUrl({ iiif_service_url: "/iiif/3/7", version: "" })).toBe(
      "/iiif/3/7/full/max/0/default.jpg",
    );
  });
});

describe("containedSize", () => {
  it("scales the longest side down to the size", () => {
    expect(containedSize({ width: 3220, height: 2063 }, 1024)).toEqual({
      width: 1024,
      height: 656,
    });
  });

  it("does not upscale and is unknown without dimensions", () => {
    expect(containedSize({ width: 300, height: 200 }, 1024)).toEqual({ width: 300, height: 200 });
    expect(containedSize({ width: null, height: 200 }, 1024)).toBeUndefined();
  });
});
