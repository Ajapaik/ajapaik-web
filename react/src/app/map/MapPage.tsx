import type { Map as LeafletMap } from "leaflet";
import { useEffect, useEffectEvent, useMemo, useState } from "react";
import { useMapEvents } from "react-leaflet";
import { Link, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";

import { BaseMap, DEFAULT_MAP_VIEW, type MapView } from "../../core/components/map/BaseMap";
import { ClusteredMarkers } from "../../core/components/map/ClusteredMarkers";
import type { MapPoint } from "../../core/components/map/clusters";
import { QueryStatus } from "../../core/components/QueryStatus";
import { readPositiveInt, withParams } from "../../core/searchParams";
import { PhotoCard } from "../gallery/PhotoCard";
import styles from "./MapPage.module.css";
import { useMapPhotos, type MapBounds } from "./queries";

// More photos would make the list slow; zooming in shows the rest.
const LIST_LIMIT = 200;
const MAX_LAT = 85;
const listItemId = (photoId: number) => `map-photo-${photoId}`;
const MIN_LAT = -85.05115;

function readMapView(params: URLSearchParams): MapView {
  const lat = Number(params.get("lat"));
  const lon = Number(params.get("lon"));
  const zoom = Number(params.get("zoom"));
  const hasCenter =
    params.has("lat") &&
    params.has("lon") &&
    lat >= MIN_LAT &&
    lat <= MAX_LAT &&
    lon >= -180 &&
    lon <= 180;
  if (!hasCenter) {
    return DEFAULT_MAP_VIEW;
  }
  return {
    center: [lat, lon],
    zoom: Number.isInteger(zoom) && zoom >= 0 && zoom <= 19 ? zoom : 15,
  };
}

// Rounded outwards to about a metre, so the area never shrinks and repeated moves share a cache key.
const roundDown = (value: number) => Math.floor(value * 1e5) / 1e5;
const roundUp = (value: number) => Math.ceil(value * 1e5) / 1e5;
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

function boundsOf(map: LeafletMap): MapBounds {
  const bounds = map.getBounds();
  return {
    sw_lat: clamp(roundDown(bounds.getSouth()), MIN_LAT, MAX_LAT),
    sw_lon: clamp(roundDown(bounds.getWest()), -180, 180),
    ne_lat: clamp(roundUp(bounds.getNorth()), MIN_LAT, MAX_LAT),
    ne_lon: clamp(roundUp(bounds.getEast()), -180, 180),
  };
}

/** Reports the map once it is shown and after every move or zoom. */
function MapMoveTracker({ onMove }: { onMove: (map: LeafletMap) => void }) {
  const map = useMapEvents({ moveend: () => onMove(map) });
  const reportInitialView = useEffectEvent(() => onMove(map));
  useEffect(() => reportInitialView(), []);
  return null;
}

/** Geotagged photos on a map, clustered where they are close, and listed in a closable panel over it. */
export function MapPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { search } = useLocation();
  const navigate = useNavigate();
  const album = readPositiveInt(searchParams, "album");
  const [initialView] = useState(() => readMapView(searchParams));
  const [bounds, setBounds] = useState<MapBounds | null>(null);
  const [isPanelOpen, setIsPanelOpen] = useState(true);
  const [highlightedId, setHighlightedId] = useState<number | null>(null);
  const { data, isPending, error, refetch } = useMapPhotos(bounds, album);

  const points = useMemo<MapPoint[]>(
    () =>
      (data?.results ?? []).flatMap(({ id, work }) => {
        const { lat, lon, azimuth } = work.location;
        return lat === null || lon === null
          ? []
          : [{ id, lat, lon, azimuth, title: work.display_text ?? "" }];
      }),
    [data],
  );

  function handleMove(map: LeafletMap) {
    setBounds(boundsOf(map));
    const center = map.getCenter();
    setSearchParams(
      (current) =>
        withParams(current, {
          lat: center.lat.toFixed(5),
          lon: center.lng.toFixed(5),
          zoom: map.getZoom(),
        }),
      { replace: true },
    );
  }

  // A marker click highlights its photo in the list, scrolls to it and opens it, as on the legacy map.
  function showPhoto(photoId: number) {
    setHighlightedId(photoId);
    setIsPanelOpen(true);
    void navigate({ pathname: String(photoId), search });
  }

  useEffect(() => {
    if (highlightedId !== null && isPanelOpen) {
      document
        .getElementById(listItemId(highlightedId))
        ?.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }, [highlightedId, isPanelOpen]);

  const results = data?.results ?? [];
  const listed = results.slice(0, LIST_LIMIT);
  const highlighted = results.find((photo) => photo.id === highlightedId);
  if (highlighted && !listed.includes(highlighted)) {
    listed.push(highlighted);
  }
  const total = data?.pagination.total ?? 0;

  return (
    <>
      <h1 className="visually-hidden">Map</h1>
      <div className={`position-relative ${styles.map}`}>
        <BaseMap view={initialView}>
          <MapMoveTracker onMove={handleMove} />
          <ClusteredMarkers
            points={points}
            highlightedId={highlightedId}
            onPointClick={(point) => showPhoto(point.id)}
          />
        </BaseMap>
        {isPanelOpen ? (
          <section
            className={`position-absolute top-0 start-0 h-100 z-1 overflow-auto bg-black bg-opacity-50 text-white p-1 ${styles.panel}`}
            aria-label="Photos on the map"
          >
            <div className="d-flex align-items-start gap-2 p-1">
              <div className="flex-grow-1">
                <h2 className="h6 mb-0">
                  {total === 1 ? "1 photo in this area" : `${total} photos in this area`}
                </h2>
                {total > listed.length && (
                  <p className="small mb-0">Showing {listed.length}; zoom in to see the others.</p>
                )}
                {album !== undefined && (
                  <Link
                    to={{ search: withParams(searchParams, { album: undefined }).toString() }}
                    replace
                    className="small link-light"
                  >
                    Show all albums
                  </Link>
                )}
              </div>
              <button
                type="button"
                className="btn-close btn-close-white"
                aria-label="Hide photos"
                onClick={() => setIsPanelOpen(false)}
              />
            </div>
            <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
              <ul className="list-unstyled d-flex flex-column gap-1 mb-0">
                {listed.map((photo) => (
                  <li
                    key={photo.id}
                    id={listItemId(photo.id)}
                    className={
                      photo.id === highlightedId
                        ? "position-relative border border-3 border-primary"
                        : "position-relative"
                    }
                    aria-current={photo.id === highlightedId || undefined}
                  >
                    <PhotoCard photo={photo} onClick={() => setHighlightedId(photo.id)} />
                  </li>
                ))}
              </ul>
            </QueryStatus>
          </section>
        ) : (
          <button
            type="button"
            className="btn btn-dark position-absolute top-0 start-0 z-1 m-2 opacity-75"
            onClick={() => setIsPanelOpen(true)}
          >
            Show photos
          </button>
        )}
      </div>
      <Outlet />
    </>
  );
}
