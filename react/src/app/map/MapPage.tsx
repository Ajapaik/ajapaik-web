import type { Map as LeafletMap } from "leaflet";
import { useEffect, useEffectEvent, useMemo, useState } from "react";
import { useMapEvents } from "react-leaflet";
import { Link, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";

import { BaseMap, DEFAULT_MAP_VIEW, type MapView } from "../../core/components/map/BaseMap";
import { ClusteredMarkers } from "../../core/components/map/ClusteredMarkers";
import type { MapPoint } from "../../core/components/map/clusters";
import { JustifiedGallery } from "../../core/components/JustifiedGallery";
import { QueryStatus } from "../../core/components/QueryStatus";
import { readPositiveInt, withParams } from "../../core/searchParams";
import { PhotoCard } from "../gallery/PhotoCard";
import styles from "./MapPage.module.css";
import { useMapPhotos, type MapBounds } from "./queries";

// More photos would make the list slow; zooming in shows the rest.
const LIST_LIMIT = 200;
const MAX_LAT = 85;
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
  return { center: [lat, lon], zoom: Number.isInteger(zoom) && zoom >= 0 && zoom <= 19 ? zoom : 15 };
}

const round = (value: number) => Math.round(value * 1e5) / 1e5;
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

function boundsOf(map: LeafletMap): MapBounds {
  const bounds = map.getBounds();
  return {
    sw_lat: round(clamp(bounds.getSouth(), MIN_LAT, MAX_LAT)),
    sw_lon: round(clamp(bounds.getWest(), -180, 180)),
    ne_lat: round(clamp(bounds.getNorth(), MIN_LAT, MAX_LAT)),
    ne_lon: round(clamp(bounds.getEast(), -180, 180)),
  };
}

/** Reports the map once it is shown and after every move or zoom. */
function MapMoveTracker({ onMove }: { onMove: (map: LeafletMap) => void }) {
  const map = useMapEvents({ moveend: () => onMove(map) });
  const reportInitialView = useEffectEvent(() => onMove(map));
  useEffect(() => reportInitialView(), []);
  return null;
}

/** Geotagged photos on a map, clustered where they are close, and listed next to it. */
export function MapPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { search } = useLocation();
  const navigate = useNavigate();
  const album = readPositiveInt(searchParams, "album");
  const [initialView] = useState(() => readMapView(searchParams));
  const [bounds, setBounds] = useState<MapBounds | null>(null);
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

  const listed = data?.results.slice(0, LIST_LIMIT) ?? [];
  const total = data?.pagination.total ?? 0;

  return (
    <>
      <h1 className="visually-hidden">Map</h1>
      <div className="row g-1">
        <div className="col-lg-8">
          <div className={styles.map}>
            <BaseMap view={initialView}>
              <MapMoveTracker onMove={handleMove} />
              <ClusteredMarkers
                points={points}
                onPointClick={(point) => void navigate({ pathname: String(point.id), search })}
              />
            </BaseMap>
          </div>
        </div>
        <section className={`col-lg-4 overflow-auto ${styles.panel}`} aria-label="Photos on the map">
          <div className="d-flex flex-wrap align-items-baseline justify-content-between gap-2 px-1 py-2">
            <h2 className="h6 mb-0">
              {total === 1 ? "1 photo in this area" : `${total} photos in this area`}
            </h2>
            {album !== undefined && (
              <Link
                to={{ search: withParams(searchParams, { album: undefined }).toString() }}
                replace
              >
                Show all albums
              </Link>
            )}
          </div>
          {total > listed.length && (
            <p className="small text-body-secondary px-1">
              Showing {listed.length}; zoom in to see the others.
            </p>
          )}
          <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
            <JustifiedGallery
              items={listed}
              getKey={(photo) => photo.id}
              getAspectRatio={(photo) => photo.media.aspect_ratio}
              renderItem={(photo) => <PhotoCard photo={photo} />}
              rowHeight={120}
            />
          </QueryStatus>
        </section>
      </div>
      <Outlet />
    </>
  );
}
