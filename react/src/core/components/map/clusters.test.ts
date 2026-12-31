import { expect, it } from "vitest";

import { createClusterIndex, type MapPoint } from "./clusters";

function point(id: number, lat: number, lon: number): MapPoint {
  return { id, lat, lon, azimuth: null, title: `Photo ${id}` };
}

it("clusters nearby photos when zoomed out and splits them when zoomed in", () => {
  const index = createClusterIndex([
    point(1, 58.38, 26.72),
    point(2, 58.3801, 26.7201),
    point(3, 59.43, 24.75),
  ]);
  const estonia: [number, number, number, number] = [21, 57, 29, 60];

  const zoomedOut = index.clusters(estonia, 7);
  expect(zoomedOut).toHaveLength(2);
  const cluster = zoomedOut.find((item) => item.kind === "cluster");
  expect(cluster).toMatchObject({ kind: "cluster", count: 2 });
  expect(zoomedOut).toContainEqual({ kind: "point", point: point(3, 59.43, 24.75) });

  const splitZoom = cluster?.kind === "cluster" ? index.expansionZoom(cluster.id) : 0;
  expect(splitZoom).toBeGreaterThan(7);
  const zoomedIn = index.clusters(estonia, 18);
  expect(zoomedIn.map((item) => (item.kind === "point" ? item.point.id : null)).sort()).toEqual([
    1, 2, 3,
  ]);
});
