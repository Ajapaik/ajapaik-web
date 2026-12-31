import type { Map as LeafletMap } from "leaflet";
import { useMemo, useState } from "react";
import { Marker, useMap, useMapEvents } from "react-leaflet";

import { createClusterIndex, type BoundingBox, type MapPoint } from "./clusters";
import { clusterMarkerIcon, photoMarkerIcon } from "./markerIcons";

type ClusteredMarkersProps = {
  points: readonly MapPoint[];
  onPointClick: (point: MapPoint) => void;
  /** The id of a point to show bigger and on top of the others. */
  highlightedId?: number | null;
};

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

function visibleArea(map: LeafletMap): { boundingBox: BoundingBox; zoom: number } {
  const bounds = map.getBounds();
  return {
    boundingBox: [
      clamp(bounds.getWest(), -180, 180),
      clamp(bounds.getSouth(), -90, 90),
      clamp(bounds.getEast(), -180, 180),
      clamp(bounds.getNorth(), -90, 90),
    ],
    zoom: map.getZoom(),
  };
}

/**
 * Photo markers, grouped into numbered clusters where they are close together.
 * Clicking a cluster zooms in until it splits up.
 */
export function ClusteredMarkers({ points, onPointClick, highlightedId }: ClusteredMarkersProps) {
  const map = useMap();
  const index = useMemo(() => createClusterIndex(points), [points]);
  const [area, setArea] = useState(() => visibleArea(map));
  useMapEvents({ moveend: () => setArea(visibleArea(map)) });

  return index.clusters(area.boundingBox, area.zoom).map((cluster) =>
    cluster.kind === "cluster" ? (
      <Marker
        key={`cluster-${cluster.id}`}
        position={[cluster.lat, cluster.lon]}
        icon={clusterMarkerIcon(cluster.count)}
        title={`${cluster.count} photos`}
        eventHandlers={{
          click: () =>
            map.flyTo(
              [cluster.lat, cluster.lon],
              Math.min(index.expansionZoom(cluster.id), map.getMaxZoom()),
            ),
        }}
      />
    ) : (
      <Marker
        key={`photo-${cluster.point.id}`}
        position={[cluster.point.lat, cluster.point.lon]}
        icon={photoMarkerIcon(cluster.point.azimuth, cluster.point.id === highlightedId)}
        zIndexOffset={cluster.point.id === highlightedId ? 1000 : 0}
        title={cluster.point.title}
        eventHandlers={{ click: () => onPointClick(cluster.point) }}
      />
    ),
  );
}
