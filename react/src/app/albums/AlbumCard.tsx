import { Link } from "react-router";

import type { AlbumCard as AlbumCardData } from "../../core/api/generated/types.gen";
import { Icon } from "../../core/components/Icon";
import { IiifImage } from "../../core/components/IiifImage";
import { photoAlbumIcon } from "../../core/icons/material";

export function AlbumCard({ album }: { album: AlbumCardData }) {
  return (
    <Link to={`/photos?album=${album.id}`} className="card h-100 text-decoration-none">
      {album.cover ? (
        <IiifImage
          media={album.cover.media}
          maxSize={400}
          alt=""
          className="card-img-top ajp-card-image"
        />
      ) : (
        <div className="card-img-top ajp-card-image d-flex align-items-center justify-content-center text-secondary">
          <Icon src={photoAlbumIcon} size={48} />
        </div>
      )}
      <div className="card-body">
        <h2 className="card-title h6 mb-1">{album.name}</h2>
        <p className="card-text small text-body-secondary">
          {album.stats.photos === 1 ? "1 photo" : `${album.stats.photos} photos`}
        </p>
      </div>
    </Link>
  );
}
