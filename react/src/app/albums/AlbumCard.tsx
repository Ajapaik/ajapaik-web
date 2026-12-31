import { useState } from "react";
import { Link } from "react-router";

import type { AlbumCard as AlbumCardData } from "../../core/api/generated/types.gen";
import { Icon } from "../../core/components/Icon";
import { IconCount } from "../../core/components/IconCount";
import { IiifImage } from "../../core/components/IiifImage";
import { useCanHover } from "../../core/hooks/useCanHover";
import { AlbumDetailsModal } from "./AlbumDetailsModal";
import {
  accountBalanceIcon,
  addLocationIcon,
  commentIcon,
  imageIcon,
  locationOnIcon,
  mapIcon,
  moreHorizIcon,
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

/**
 * An album tile for a `JustifiedGallery`: the cover with the album's name and counts over it.
 * Links to geotag the album, show it on the map and open its details appear below the counts on
 * hover, growing the caption upwards; on touch screens they are always shown.
 */
export function AlbumCard({ album }: { album: AlbumCardData }) {
  const { stats } = album;
  const typeIcon = albumTypeIcon(album);
  const canHover = useCanHover();
  const [isActive, setIsActive] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const showActions = !canHover || isActive;
  const albumUrl = `/photos?album=${album.id}`;

  return (
    <div
      className="h-100 bg-dark text-white"
      onMouseEnter={() => setIsActive(true)}
      onMouseLeave={() => setIsActive(false)}
      onFocus={() => setIsActive(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setIsActive(false);
        }
      }}
    >
      {/* The caption link below is the accessible one; this makes the whole cover clickable. */}
      <Link to={albumUrl} className="d-block h-100" tabIndex={-1} aria-hidden="true">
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
      </Link>
      <div className="position-absolute bottom-0 start-0 end-0 bg-black bg-opacity-75 px-2 py-1">
        <Link to={albumUrl} className="d-block text-white text-decoration-none">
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
        </Link>
        {showActions && (
          <div className="d-flex justify-content-end gap-2">
            <Link to={`/geotag?album=${album.id}`} className="link-light" title="Geotag photos">
              <Icon src={addLocationIcon} label="Geotag photos" size={28} />
            </Link>
            {stats.geotagged_photos > 0 && (
              <Link to={`/map?album=${album.id}`} className="link-light" title="Show on map">
                <Icon src={mapIcon} label="Show on map" size={28} />
              </Link>
            )}
            <button
              type="button"
              className="btn btn-link link-light p-0"
              title="Album details"
              onClick={() => setShowDetails(true)}
            >
              <Icon src={moreHorizIcon} label="Album details" size={28} />
            </button>
          </div>
        )}
      </div>
      {showDetails && (
        <AlbumDetailsModal albumId={album.id} onClose={() => setShowDetails(false)} />
      )}
    </div>
  );
}
