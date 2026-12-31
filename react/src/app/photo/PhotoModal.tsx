import { Link, useLocation, useNavigate, useParams } from "react-router";

import type { PhotoDetail } from "../../core/api/generated/types.gen";
import { Icon } from "../../core/components/Icon";
import { IiifImage } from "../../core/components/IiifImage";
import { Modal } from "../../core/components/Modal";
import { QueryStatus } from "../../core/components/QueryStatus";
import { addLocationIcon, mapIcon } from "../../core/icons/material";
import { PhotoDetails } from "./PhotoDetails";
import { usePhotoDetail } from "./queries";

const PREVIEW_SIZE = 1024;

function PhotoActions({ photo }: { photo: PhotoDetail }) {
  const { pathname } = useLocation();
  const { lat, lon } = photo.work.location;
  // On the map page the photo's marker is already on the map behind the modal.
  const showMapLink = lat !== null && lon !== null && !pathname.startsWith("/map");
  return (
    <div className="d-flex flex-wrap gap-2 mb-3">
      <Link
        to={`/geotag?photo=${photo.id}`}
        className="btn btn-primary btn-sm d-flex align-items-center gap-1"
      >
        <Icon src={addLocationIcon} size={18} />
        Geotag
      </Link>
      {showMapLink && (
        <Link
          to={`/map?lat=${lat}&lon=${lon}&zoom=17`}
          className="btn btn-outline-secondary btn-sm d-flex align-items-center gap-1"
        >
          <Icon src={mapIcon} size={18} />
          Show on map
        </Link>
      )}
    </div>
  );
}

/** A photo over the page that opened it; closing it returns there with the same filters. */
export function PhotoModal() {
  const photoId = Number(useParams().photoId);
  const { search } = useLocation();
  const navigate = useNavigate();
  const { data: photo, isPending, error, refetch } = usePhotoDetail(photoId);

  return (
    <Modal
      title={photo?.work.title ?? photo?.work.display_text ?? "Photo"}
      onClose={() => void navigate({ pathname: "..", search })}
    >
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {photo && (
          <>
            <IiifImage
              media={photo.media}
              maxSize={PREVIEW_SIZE}
              alt={photo.work.display_text ?? ""}
              className="ajp-photo-modal-image mb-3"
              loading="eager"
            />
            <PhotoActions photo={photo} />
            <PhotoDetails photo={photo} />
          </>
        )}
      </QueryStatus>
    </Modal>
  );
}
