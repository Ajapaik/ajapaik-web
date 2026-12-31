import { useLocation, useNavigate, useParams } from "react-router";

import { IiifImage } from "../../core/components/IiifImage";
import { Modal } from "../../core/components/Modal";
import { QueryStatus } from "../../core/components/QueryStatus";
import { PhotoDetails } from "./PhotoDetails";
import { usePhotoDetail } from "./queries";

const PREVIEW_SIZE = 1024;

/** A photo over the gallery; closing it returns to the gallery with the same filters. */
export function PhotoModal() {
  const photoId = Number(useParams().photoId);
  const { search } = useLocation();
  const navigate = useNavigate();
  const { data: photo, isPending, error, refetch } = usePhotoDetail(photoId);

  return (
    <Modal
      title={photo?.work.title ?? photo?.work.display_text ?? "Photo"}
      onClose={() => void navigate({ pathname: "/photos", search })}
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
            <PhotoDetails photo={photo} />
          </>
        )}
      </QueryStatus>
    </Modal>
  );
}
