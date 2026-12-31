import { Link, useLocation } from "react-router";

import type { GalleryPhoto, Location } from "../../core/api/generated/types.gen";
import { Icon } from "../../core/components/Icon";
import { IconCount } from "../../core/components/IconCount";
import { IiifImage } from "../../core/components/IiifImage";
import {
  locationOffIcon,
  locationOnIcon,
  navigationIcon,
  photoCameraIcon,
} from "../../core/icons/material";

function LocationIcon({ location }: { location: Location }) {
  if (location.lat === null || location.lon === null) {
    return <Icon src={locationOffIcon} label="No location" size={20} />;
  }
  if (location.azimuth === null) {
    return <Icon src={locationOnIcon} label="Has a location" size={20} />;
  }
  return (
    <span className="d-inline-flex" style={{ transform: `rotate(${location.azimuth}deg)` }}>
      <Icon src={navigationIcon} label="Has a location and view direction" size={20} />
    </span>
  );
}

/** A photo tile for a `JustifiedGallery`: the photo with its text over it, like the legacy gallery. */
export function PhotoCard({ photo, onClick }: { photo: GalleryPhoto; onClick?: () => void }) {
  const { search } = useLocation();
  const text = photo.work.display_text ?? "";
  const rephotos = photo.stats.rephoto_count;
  return (
    <Link
      to={{ pathname: String(photo.id), search }}
      onClick={onClick}
      className="d-block h-100 bg-dark text-white text-decoration-none"
    >
      <IiifImage
        media={photo.media}
        maxSize={400}
        alt={text}
        className="d-block w-100 h-100 object-fit-cover"
      />
      <div className="position-absolute bottom-0 start-0 end-0 d-flex align-items-center gap-2 bg-black bg-opacity-75 px-2 py-1 small">
        <span className="flex-grow-1 fw-bold text-truncate" title={text}>
          {text}
        </span>
        {rephotos > 0 && (
          <IconCount
            icon={photoCameraIcon}
            count={rephotos}
            label={rephotos === 1 ? "1 rephoto" : `${rephotos} rephotos`}
          />
        )}
        <LocationIcon location={photo.work.location} />
      </div>
    </Link>
  );
}
