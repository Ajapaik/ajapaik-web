import { Link, useLocation } from "react-router";

import type { GalleryPhoto } from "../../core/api/generated/types.gen";
import { IiifImage } from "../../core/components/IiifImage";

export function PhotoCard({ photo }: { photo: GalleryPhoto }) {
  const { search } = useLocation();
  const text = photo.work.display_text ?? "";
  return (
    <Link
      to={{ pathname: `/photos/${photo.id}`, search }}
      className="card h-100 text-decoration-none"
    >
      <IiifImage
        media={photo.media}
        maxSize={400}
        alt={text}
        className="card-img-top ajp-card-image"
      />
      <div className="card-body p-2">
        <p className="card-text small text-truncate mb-0" title={text}>
          {text}
        </p>
        {photo.work.dating.text && (
          <p className="card-text small text-body-secondary mb-0">{photo.work.dating.text}</p>
        )}
      </div>
    </Link>
  );
}
