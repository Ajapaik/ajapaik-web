import { expect, it } from "vitest";

import { bearing } from "./geo";

it("gives compass bearings in whole degrees", () => {
  const tartu = { lat: 58.38, lon: 26.72 };
  expect(bearing(tartu, { lat: 58.39, lon: 26.72 })).toBe(0);
  expect(bearing(tartu, { lat: 58.38, lon: 26.73 })).toBe(90);
  expect(bearing(tartu, { lat: 58.37, lon: 26.72 })).toBe(180);
  expect(bearing(tartu, { lat: 58.38, lon: 26.71 })).toBe(270);
});
