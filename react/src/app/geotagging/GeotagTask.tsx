import { useState } from "react";
import { Link } from "react-router";

import { formErrors } from "../../core/api/errors";
import type {
  DifficultyFeedbackRequestLevelEnum,
  GeotaggingState,
  NewGeotagOriginEnum,
  PhotoDetail,
} from "../../core/api/generated/types.gen";
import { IiifImage } from "../../core/components/IiifImage";
import type { MapView } from "../../core/components/map/BaseMap";
import { bearing, type LatLon } from "../../core/geo";
import { GeotaggingMap, type PlacedPhoto } from "./GeotaggingMap";
import styles from "./GeotaggingPage.module.css";
import { useAddGeotag, useConfirmLocation, useDifficultyFeedback } from "./queries";

const DIFFICULTY_LEVELS: { level: DifficultyFeedbackRequestLevelEnum; label: string }[] = [
  { level: 1, label: "A little" },
  { level: 2, label: "Somewhat" },
  { level: 3, label: "A lot" },
];

function DifficultyFeedback({ photoId }: { photoId: number }) {
  const feedback = useDifficultyFeedback(photoId);
  if (feedback.isSuccess) {
    return <p className="small text-body-secondary">Thank you for the feedback.</p>;
  }
  return (
    <fieldset className="mb-3">
      <legend className="fs-6">How much has this place changed?</legend>
      <div className="btn-group btn-group-sm">
        {DIFFICULTY_LEVELS.map(({ level, label }) => (
          <button
            key={level}
            type="button"
            className="btn btn-outline-secondary"
            disabled={feedback.isPending}
            onClick={() => feedback.mutate(level)}
          >
            {label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function errorText(error: Error): string {
  const { form, fields } = formErrors(error);
  return [...form, ...Object.values(fields).flat()].join(" ");
}

function geotaggerText(count: number): string {
  if (count === 0) {
    return "Nobody has geotagged this photo yet.";
  }
  return count === 1
    ? "1 person has geotagged this photo."
    : `${count} people have geotagged this photo.`;
}

type GeotagTaskProps = {
  photo: PhotoDetail;
  geotagging: GeotaggingState;
  origin: NewGeotagOriginEnum;
  mapView: MapView;
  onMapViewChange: (view: MapView) => void;
  /** Shows a Skip button; in the game. */
  onSkip?: () => void;
  isSkipping?: boolean;
  /** Shows a Next photo button after geotagging; otherwise a link to the game. */
  onNext?: () => void;
};

/**
 * Geotag one photo: place it on the map, optionally with the view direction, and save. Users who
 * have not confirmed the photo's current location may confirm it instead.
 */
export function GeotagTask({
  photo,
  geotagging,
  origin,
  mapView,
  onMapViewChange,
  onSkip,
  isSkipping = false,
  onNext,
}: GeotagTaskProps) {
  // The camera stays in the middle of the map, so its centre is the suggested location.
  const [hasMoved, setHasMoved] = useState(false);
  const [direction, setDirection] = useState<LatLon | null>(null);
  const [placed, setPlaced] = useState<PlacedPhoto | null>(null);
  const [showCurrentLocation, setShowCurrentLocation] = useState(false);
  const addGeotag = useAddGeotag(photo.id);
  const confirmLocation = useConfirmLocation(photo.id);
  const result = addGeotag.data;
  const isDone = result !== undefined || confirmLocation.isSuccess;
  const center = { lat: mapView.center[0], lon: mapView.center[1] };
  const azimuth = direction ? bearing(center, direction) : null;
  const error = addGeotag.error ?? confirmLocation.error;

  const { lat, lon } = photo.work.location;
  const currentLocation = lat !== null && lon !== null ? { lat, lon } : null;
  const estimated = result?.photo_location;
  const knownLocation =
    estimated && estimated.lat !== null && estimated.lon !== null
      ? { lat: estimated.lat, lon: estimated.lon }
      : showCurrentLocation
        ? currentLocation
        : null;

  function save() {
    const guess = { location: center, direction };
    addGeotag.mutate(
      {
        lat: center.lat,
        lon: center.lon,
        azimuth,
        azimuth_line_end: direction,
        origin,
        type: "map",
        map_type: "open_street_map",
        zoom_level: Math.round(mapView.zoom),
      },
      { onSuccess: () => setPlaced(guess) },
    );
  }

  const date = photo.work.dating.text ?? photo.work.dating.date;
  let instructions = "Drag the map until the camera is where the photo was taken.";
  if (azimuth !== null) {
    instructions = `The photographer faced ${azimuth}°. Click the map again to change the direction.`;
  } else if (hasMoved) {
    instructions =
      "Click the map in the direction the photographer faced, or save the location only.";
  }

  return (
    <div className="row g-1">
      <div className="col-lg-4">
        <div className="card card-body">
          <IiifImage
            media={photo.media}
            maxSize={1024}
            alt={photo.work.display_text ?? ""}
            className="img-fluid d-block mx-auto mb-2"
            loading="eager"
          />
          <h1 className="h5">{photo.work.display_text ?? "Photo"}</h1>
          {date && <p className="small text-body-secondary mb-1">{date}</p>}
          <p className="small mb-3">
            {geotaggerText(result?.geotagger_count ?? geotagging.geotagger_count)}
          </p>
          {error && (
            <div className="alert alert-danger py-2" role="alert">
              {errorText(error)}
            </div>
          )}
          {isDone ? (
            <>
              {result && (
                <output className="alert d-block alert-success">
                  {result.feedback_message && (
                    <span className="d-block mb-1">{result.feedback_message}</span>
                  )}
                  <span className="d-block fw-bold">
                    {result.points === 1
                      ? "You earned 1 point."
                      : `You earned ${result.points} points.`}
                  </span>
                  {result.flip && <span className="d-block mt-1">{result.flip.message}</span>}
                </output>
              )}
              {confirmLocation.isSuccess && (
                <output className="alert d-block alert-success">
                  Thank you for confirming the location.
                </output>
              )}
              {result && <DifficultyFeedback photoId={photo.id} />}
              {onNext ? (
                <button type="button" className="btn btn-primary" onClick={onNext}>
                  Next photo
                </button>
              ) : (
                <Link to="/geotag" className="btn btn-primary">
                  Geotag more photos
                </Link>
              )}
            </>
          ) : (
            <>
              <p className="mb-2">{instructions}</p>
              <div className="d-flex flex-wrap gap-2">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!hasMoved || addGeotag.isPending}
                  onClick={save}
                >
                  Save
                </button>
                {onSkip && (
                  <button
                    type="button"
                    className="btn btn-outline-secondary"
                    disabled={isSkipping}
                    onClick={onSkip}
                  >
                    Skip
                  </button>
                )}
              </div>
              {geotagging.viewer_can_confirm_location && currentLocation && (
                <div className="border-top mt-3 pt-3">
                  {showCurrentLocation ? (
                    <>
                      <p className="mb-2">
                        The green pin shows where others have placed this photo.
                      </p>
                      <button
                        type="button"
                        className="btn btn-success"
                        disabled={confirmLocation.isPending}
                        onClick={() => confirmLocation.mutate()}
                      >
                        Confirm this location
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-link p-0"
                      onClick={() => setShowCurrentLocation(true)}
                    >
                      Show the current location to confirm it
                    </button>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>
      <div className="col-lg-8">
        <div className={styles.map}>
          <GeotaggingMap
            initialView={mapView}
            onViewChange={onMapViewChange}
            placing={!isDone}
            direction={direction}
            onDirectionChange={setDirection}
            onDragStart={() => {
              setHasMoved(true);
              setDirection(null);
            }}
            placed={placed}
            knownLocation={knownLocation}
          />
        </div>
      </div>
    </div>
  );
}
