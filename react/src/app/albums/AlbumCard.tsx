import { Link } from "react-router";

import type { AlbumCard as AlbumCardData } from "../../core/api/generated/types.gen";
import { Icon } from "../../core/components/Icon";
import { IconCount } from "../../core/components/IconCount";
import { IiifImage } from "../../core/components/IiifImage";
import {
  accountBalanceIcon,
  commentIcon,
  imageIcon,
  locationOnIcon,
  movieIcon,
  personPinIcon,
  photoAlbumIcon,
  photoCameraIcon,
} from "../../core/icons/material";

function countText(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

function albumTypeIcon(album: AlbumCardData): { src: string; label: string } {
  if (album.film_stills) {
    return { src: movieIcon, label: "Film album" };
  }
  if (album.type === "person") {
    return { src: personPinIcon, label: "Person album" };
  }
  if (album.type === "collection") {
    return { src: accountBalanceIcon, label: "Collection album" };
  }
  return { src: photoAlbumIcon, label: "Album" };
}

/** An album tile for a `JustifiedGallery`: the cover with the album's name and counts over it. */
export function AlbumCard({ album }: { album: AlbumCardData }) {
  const { stats } = album;
  const typeIcon = albumTypeIcon(album);
  return (
    <Link
      to={`/photos?album=${album.id}`}
      className="d-block h-100 bg-dark text-white text-decoration-none"
    >
      {album.cover ? (
        <IiifImage
          media={album.cover.media}
          maxSize={400}
          alt=""
          className="d-block w-100 h-100 object-fit-cover"
        />
      ) : (
        <div className="d-flex h-100 align-items-center justify-content-center text-secondary">
          <Icon src={photoAlbumIcon} size={64} />
        </div>
      )}
      <div className="position-absolute bottom-0 start-0 end-0 bg-black bg-opacity-75 px-2 py-1">
        <Icon src={typeIcon.src} label={typeIcon.label} size={20} />
        <h2 className="h6 fw-bold text-uppercase text-truncate my-1" title={album.name}>
          {album.name}
        </h2>
        <div className="d-flex flex-wrap gap-2 small">
          <IconCount
            icon={imageIcon}
            count={stats.photos}
            label={countText(stats.photos, "photo", "photos")}
          />
          {stats.geotagged_photos > 0 && (
            <IconCount
              icon={locationOnIcon}
              count={stats.geotagged_photos}
              label={countText(stats.geotagged_photos, "geotagged photo", "geotagged photos")}
            />
          )}
          {stats.rephotos > 0 && (
            <IconCount
              icon={photoCameraIcon}
              count={stats.rephotos}
              label={countText(stats.rephotos, "rephoto", "rephotos")}
            />
          )}
          {stats.comments > 0 && (
            <IconCount
              icon={commentIcon}
              count={stats.comments}
              label={countText(stats.comments, "comment", "comments")}
            />
          )}
        </div>
      </div>
    </Link>
  );
}
