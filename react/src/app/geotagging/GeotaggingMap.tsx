import type { LeafletMouseEvent, Map as LeafletMap, Marker as LeafletMarker } from "leaflet";
import { useEffect } from "react";
import { Marker, Polyline, useMap, useMapEvents } from "react-leaflet";

import { BaseMap, type MapView } from "../../core/components/map/BaseMap";
import { pinMarkerIcon } from "../../core/components/map/markerIcons";
import type { LatLon } from "../../core/geo";

// Bootstrap's $danger, the colour of the user's pin.
const DIRECTION_LINE_COLOR = "#dc3545";
const guessIcon = pinMarkerIcon("danger");
const knownLocationIcon = pinMarkerIcon("success");

type GeotaggingMapProps = {
  initialView: MapView;
  /** Where the user thinks the photo was taken. */
  guess: LatLon | null;
  /** A point in the direction the photographer faced. */
  direction: LatLon | null;
  /** A location already known from earlier geotags, if it should be shown. */
  knownLocation: LatLon | null;
  onMapClick?: (point: LatLon) => void;
  onGuessMove: (point: LatLon) => void;
  onViewChange: (view: MapView) => void;
};

function MapEvents({
  onMapClick,
  onViewChange,
}: Pick<GeotaggingMapProps, "onMapClick" | "onViewChange">) {
  const map: LeafletMap = useMapEvents({
    click: (event: LeafletMouseEvent) => {
      const { lat, lng } = event.latlng.wrap();
      onMapClick?.({ lat, lon: lng });
    },
    moveend: () => {
      const center = map.getCenter();
      onViewChange({ center: [center.lat, center.lng], zoom: map.getZoom() });
    },
  });
  return null;
}

/** Pans to a location when it is first shown. */
function PanTo({ lat, lon }: LatLon) {
  const map = useMap();
  useEffect(() => {
    map.flyTo([lat, lon], Math.max(map.getZoom(), 15));
  }, [map, lat, lon]);
  return null;
}

/** The geotagging map: a click places the photo, a second click shows the view direction. */
export function GeotaggingMap({
  initialView,
  guess,
  direction,
  knownLocation,
  onMapClick,
  onGuessMove,
  onViewChange,
}: GeotaggingMapProps) {
  return (
    <BaseMap view={initialView}>
      <MapEvents onMapClick={onMapClick} onViewChange={onViewChange} />
      {guess && (
        <Marker
          position={[guess.lat, guess.lon]}
          icon={guessIcon}
          title="Your location"
          draggable={onMapClick !== undefined}
          eventHandlers={{
            dragend: (event) => {
              const { lat, lng } = (event.target as LeafletMarker).getLatLng();
              onGuessMove({ lat, lon: lng });
            },
          }}
        />
      )}
      {guess && direction && (
        <Polyline
          positions={[
            [guess.lat, guess.lon],
            [direction.lat, direction.lon],
          ]}
          pathOptions={{ color: DIRECTION_LINE_COLOR, weight: 3 }}
        />
      )}
      {knownLocation && (
        <>
          <Marker
            position={[knownLocation.lat, knownLocation.lon]}
            icon={knownLocationIcon}
            title="Current location"
          />
          <PanTo lat={knownLocation.lat} lon={knownLocation.lon} />
        </>
      )}
    </BaseMap>
  );
}
