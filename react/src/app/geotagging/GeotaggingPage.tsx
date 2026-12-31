import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { DEFAULT_MAP_VIEW, type MapView } from "../../core/components/map/BaseMap";
import { QueryStatus } from "../../core/components/QueryStatus";
import { readPositiveInt } from "../../core/searchParams";
import { useLoginModal } from "../auth/loginContext";
import { useSession } from "../auth/queries";
import { usePhotoDetail } from "../photo/queries";
import { GeotagTask } from "./GeotagTask";
import { useNextPhotoToGeotag, usePhotoGeotaggingState, useSkipPhoto } from "./queries";

type MapViewProps = { mapView: MapView; onMapViewChange: (view: MapView) => void };

/** The geotagging game: photos one after another, from all photos or from one album. */
function NextPhotoTask({ album, ...mapViewProps }: { album?: number } & MapViewProps) {
  const [round, setRound] = useState(0);
  const { data, isPending, error, refetch } = useNextPhotoToGeotag(album, round);
  const skip = useSkipPhoto();
  const nextRound = () => setRound((current) => current + 1);
  const photo = data?.photo;
  const geotagging = data?.geotagging;

  return (
    <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
      {photo && geotagging ? (
        <>
          {data.progress.user_seen_all && (
            <output className="alert d-block alert-info py-2 mb-1">
              You have seen all photos here, so they are shown again.
            </output>
          )}
          <GeotagTask
            key={round}
            photo={photo}
            geotagging={geotagging}
            origin="game"
            onSkip={() => skip.mutate(photo.id, { onSuccess: nextRound })}
            isSkipping={skip.isPending}
            onNext={nextRound}
            {...mapViewProps}
          />
        </>
      ) : (
        <output className="alert d-block alert-info m-2">
          There are no photos left to geotag here. <Link to="/photos">Browse photos</Link>
        </output>
      )}
    </QueryStatus>
  );
}

/** Geotag one photo, e.g. from the photo modal. */
function SinglePhotoTask({ photoId, ...mapViewProps }: { photoId: number } & MapViewProps) {
  const photo = usePhotoDetail(photoId);
  const geotagging = usePhotoGeotaggingState(photoId);
  return (
    <QueryStatus
      isPending={photo.isPending || geotagging.isPending}
      error={photo.error ?? geotagging.error}
      onRetry={() => {
        void photo.refetch();
        void geotagging.refetch();
      }}
    >
      {photo.data && geotagging.data && (
        <GeotagTask
          photo={photo.data}
          geotagging={geotagging.data}
          origin="gallery"
          {...mapViewProps}
        />
      )}
    </QueryStatus>
  );
}

function GeotaggingGame() {
  const [searchParams] = useSearchParams();
  const photoId = readPositiveInt(searchParams, "photo");
  const album = readPositiveInt(searchParams, "album");
  // The map keeps its view from photo to photo, as photos of an album are often close together.
  const [mapView, setMapView] = useState(DEFAULT_MAP_VIEW);
  return photoId === undefined ? (
    <NextPhotoTask album={album} mapView={mapView} onMapViewChange={setMapView} />
  ) : (
    <SinglePhotoTask
      key={photoId}
      photoId={photoId}
      mapView={mapView}
      onMapViewChange={setMapView}
    />
  );
}

/** Show on a map where photos were taken. Saving geotags needs a registered user. */
export function GeotaggingPage() {
  const { data: session, isPending, error, refetch } = useSession();
  const { openLogin } = useLoginModal();
  return (
    <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
      {session?.user ? (
        <GeotaggingGame />
      ) : (
        <div className="text-center py-5">
          <h1 className="h3">Geotag photos</h1>
          <p>Log in to show on a map where historic photos were taken.</p>
          <button type="button" className="btn btn-primary" onClick={() => openLogin()}>
            Log in
          </button>
        </div>
      )}
    </QueryStatus>
  );
}
