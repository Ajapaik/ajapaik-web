import Supercluster from "supercluster";

export type MapPoint = {
  id: number;
  lat: number;
  lon: number;
  /** View direction in degrees, 0 is north. */
  azimuth: number | null;
  title: string;
};

/** West, south, east and north edges in degrees. */
export type BoundingBox = [number, number, number, number];

export type MapCluster =
  | { kind: "cluster"; id: number; lat: number; lon: number; count: number }
  | { kind: "point"; point: MapPoint };

type PointProperties = { point: MapPoint };

/** Groups points that are close to each other at the given zoom level, like the legacy map. */
export function createClusterIndex(points: readonly MapPoint[]) {
  const index = new Supercluster<PointProperties, PointProperties>({ radius: 60, maxZoom: 17 });
  index.load(
    points.map((point) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [point.lon, point.lat] },
      properties: { point },
    })),
  );
  return {
    clusters(boundingBox: BoundingBox, zoom: number): MapCluster[] {
      return index.getClusters(boundingBox, Math.round(zoom)).map((feature) => {
        const { properties } = feature;
        if ("cluster" in properties && properties.cluster) {
          const [lon = 0, lat = 0] = feature.geometry.coordinates;
          return {
            kind: "cluster",
            id: properties.cluster_id,
            lat,
            lon,
            count: properties.point_count,
          };
        }
        return { kind: "point", point: properties.point };
      });
    },
    /** The zoom level at which the cluster splits up. */
    expansionZoom(clusterId: number): number {
      return index.getClusterExpansionZoom(clusterId);
    },
  };
}
