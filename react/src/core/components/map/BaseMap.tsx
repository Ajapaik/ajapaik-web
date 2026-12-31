import type { LatLngTuple } from "leaflet";
import type { ReactNode } from "react";
import { MapContainer, TileLayer, ZoomControl } from "react-leaflet";

export type MapView = { center: LatLngTuple; zoom: number };

/** Estonia, where most of Ajapaik's photos are. */
export const DEFAULT_MAP_VIEW: MapView = { center: [58.6, 25.0], zoom: 7 };

const MAX_ZOOM = 19;

type BaseMapProps = {
  view: MapView;
  children?: ReactNode;
  className?: string;
  /** Zoom around the centre instead of the cursor, for maps where the centre marks a location. */
  zoomAroundCenter?: boolean;
};

/**
 * A Leaflet map with OpenStreetMap tiles and zoom buttons on the right, leaving the left side for
 * panels. `view` is only the initial view. The map is its own stacking context (`z-0`), so
 * elements positioned over it only need `z-1`.
 */
export function BaseMap({
  view,
  children,
  className = "h-100 w-100 z-0",
  zoomAroundCenter = false,
}: BaseMapProps) {
  return (
    <MapContainer
      center={view.center}
      zoom={view.zoom}
      maxZoom={MAX_ZOOM}
      zoomControl={false}
      scrollWheelZoom={zoomAroundCenter ? "center" : true}
      touchZoom={zoomAroundCenter ? "center" : true}
      doubleClickZoom={zoomAroundCenter ? "center" : true}
      className={className}
    >
      <ZoomControl position="topright" />
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={MAX_ZOOM}
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
      />
      {children}
    </MapContainer>
  );
}
