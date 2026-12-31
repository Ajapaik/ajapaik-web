import type { LeafletMouseEvent } from "leaflet";
import { useEffect, useState } from "react";
import { Marker, Polyline, useMap, useMapEvents } from "react-leaflet";

import { BaseMap, type MapView } from "../../core/components/map/BaseMap";
import { cameraMarkerIcon, pinMarkerIcon } from "../../core/components/map/markerIcons";
import type { LatLon } from "../../core/geo";
import cameraMarker from "../../core/icons/camera-marker.svg";

// Bootstrap's $danger. Sparse dots follow the cursor; dense dots show a chosen direction.
const DIRECTION_LINE = { color: "#dc3545", weight: 3, lineCap: "round" } as const;
const FOLLOWING_DASHES = "1 10";
const CHOSEN_DASHES = "1 5";
const knownLocationIcon = pinMarkerIcon("success");

export type PlacedPhoto = { location: LatLon; direction: LatLon | null };

type GeotaggingMapProps = {
  initialView: MapView;
  onViewChange: (view: MapView) => void;
  /** While placing, the camera stays at the centre and a click sets the view direction. */
  placing: boolean;
  /** A point in the direction the photographer faced, while placing. */
  direction: LatLon | null;
  onDirectionChange: (direction: LatLon | null) => void;
  /** The user starts dragging the map, which moves the camera. */
  onDragStart: () => void;
  /** The saved location, shown once placing is done. */
  placed: PlacedPhoto | null;
  /** A location known from earlier geotags, if it should be shown. */
  knownLocation: LatLon | null;
};

function toLatLon({ lat, lng }: { lat: number; lng: number }): LatLon {
  return { lat, lon: lng };
}

type PlacingEventsProps = Pick<
  GeotaggingMapProps,
  "placing" | "direction" | "onDirectionChange" | "onDragStart" | "onViewChange"
> & {
  onCenterMove: (center: LatLon) => void;
  onCursorMove: (cursor: LatLon | null) => void;
};

function PlacingEvents({
  placing,
  direction,
  onDirectionChange,
  onDragStart,
  onViewChange,
  onCenterMove,
  onCursorMove,
}: PlacingEventsProps) {
  const map = useMapEvents({
    move: () => onCenterMove(toLatLon(map.getCenter())),
    moveend: () => {
      const center = map.getCenter();
      onViewChange({ center: [center.lat, center.lng], zoom: map.getZoom() });
    },
    dragstart: () => {
      onCursorMove(null);
      onDragStart();
    },
    mousemove: (event: LeafletMouseEvent) => onCursorMove(toLatLon(event.latlng.wrap())),
    mouseout: () => onCursorMove(null),
    // A click chooses the direction; another click lets the line follow the cursor again.
    click: (event: LeafletMouseEvent) => {
      if (placing) {
        onDirectionChange(direction ? null : toLatLon(event.latlng.wrap()));
      }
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

function DirectionLine({ from, to, chosen }: { from: LatLon; to: LatLon; chosen: boolean }) {
  return (
    <Polyline
      positions={[
        [from.lat, from.lon],
        [to.lat, to.lon],
      ]}
      pathOptions={{ ...DIRECTION_LINE, dashArray: chosen ? CHOSEN_DASHES : FOLLOWING_DASHES }}
      interactive={false}
    />
  );
}

/**
 * The geotagging map, as in the legacy geotagger: the user drags the map until the camera in the
 * middle is where the photo was taken, and clicks in the direction the photographer faced.
 */
export function GeotaggingMap({
  initialView,
  onViewChange,
  placing,
  direction,
  onDirectionChange,
  onDragStart,
  placed,
  knownLocation,
}: GeotaggingMapProps) {
  const [center, setCenter] = useState<LatLon>({
    lat: initialView.center[0],
    lon: initialView.center[1],
  });
  const [cursor, setCursor] = useState<LatLon | null>(null);
  const lineEnd = direction ?? cursor;

  return (
    <div className="position-relative h-100">
      <BaseMap view={initialView} zoomAroundCenter={placing}>
        <PlacingEvents
          placing={placing}
          direction={direction}
          onDirectionChange={onDirectionChange}
          onDragStart={onDragStart}
          onViewChange={onViewChange}
          onCenterMove={setCenter}
          onCursorMove={setCursor}
        />
        {placing && lineEnd && (
          <DirectionLine from={center} to={lineEnd} chosen={direction !== null} />
        )}
        {placed && (
          <>
            <Marker
              position={[placed.location.lat, placed.location.lon]}
              icon={cameraMarkerIcon}
              title="Your location"
            />
            {placed.direction && (
              <DirectionLine from={placed.location} to={placed.direction} chosen />
            )}
          </>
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
      {placing && (
        // The camera's arrow points at the centre of the map.
        <img
          src={cameraMarker}
          alt=""
          width={24}
          height={33}
          className="position-absolute bottom-50 start-50 translate-middle-x z-1 pe-none"
        />
      )}
    </div>
  );
}
