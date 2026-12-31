import { useState } from "react";
import { Link } from "react-router";

import type { AlbumDetail } from "../../core/api/generated/types.gen";
import { Modal } from "../../core/components/Modal";
import { QueryStatus } from "../../core/components/QueryStatus";
import { useSession } from "../auth/queries";
import { AlbumLeaderboardModal } from "./AlbumLeaderboardModal";
import { useAlbumDetail } from "./queries";

function plural(count: number, one: string, many: string): string {
  return count === 1 ? one : many;
}

/** What the album holds and how much the user has contributed, as in the legacy album info. */
function AlbumSummary({ album }: { album: AlbumDetail }) {
  const { stats, viewer } = album;
  const onMap =
    stats.photos > 0 && stats.geotagged_photos === stats.photos
      ? "all the pictures on the map."
      : `${stats.geotagged_photos} ${plural(stats.geotagged_photos, "picture", "pictures")} on the map.`;
  let viewerGeotags: string | null = null;
  if (viewer) {
    if (viewer.geotagged_photos === 0) {
      viewerGeotags = "You haven't made any location suggestions for pictures in this album.";
    } else if (viewer.geotagged_photos === stats.photos) {
      viewerGeotags = "You have made a location suggestion for all the pictures from this album.";
    } else {
      viewerGeotags = `You have made a location suggestion for ${viewer.geotagged_photos} ${plural(viewer.geotagged_photos, "picture", "pictures")} in this album.`;
    }
  }
  const viewerMadeAllRephotos = viewer !== null && viewer.rephotos === stats.rephotos;

  return (
    <>
      <p className="mb-1">
        Album has {stats.photos} historic {plural(stats.photos, "picture", "pictures")},{" "}
        {stats.geotaggers} {plural(stats.geotaggers, "user has", "users have")} put {onMap}
      </p>
      {viewerGeotags && <p className="mb-1">{viewerGeotags}</p>}
      {stats.rephotographers > 0 && !viewerMadeAllRephotos && (
        <p className="mb-1">
          {stats.rephotographers} {plural(stats.rephotographers, "user has", "users have")} made{" "}
          {stats.rephotos} {plural(stats.rephotos, "rephotograph", "rephotographs")} for{" "}
          {stats.rephotographed_photos}{" "}
          {plural(stats.rephotographed_photos, "picture", "pictures")} in the album.
        </p>
      )}
      {viewer && viewer.rephotos > 0 && (
        <p className="mb-1">
          You have made {viewer.rephotos} {plural(viewer.rephotos, "rephoto", "rephotos")} for{" "}
          {viewer.rephotographed_photos}{" "}
          {plural(viewer.rephotographed_photos, "picture", "pictures")} in the album.
        </p>
      )}
      {album.nearby_albums.length > 0 && (
        <p className="mt-3 mb-0">
          Some nearby albums:{" "}
          {album.nearby_albums.map((nearby, index) => (
            <span key={nearby.id}>
              {index > 0 && ", "}
              <Link to={`/photos?album=${nearby.id}`}>{nearby.name}</Link>
            </span>
          ))}
        </p>
      )}
    </>
  );
}

/** Copies a link to the album; shows the link to copy by hand where the clipboard is unavailable. */
function ShareButton({ albumId }: { albumId: number }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const link = `${window.location.origin}/photos?album=${albumId}`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <>
      {state === "failed" && (
        <input
          className="form-control form-control-sm w-auto flex-grow-1"
          value={link}
          readOnly
          aria-label="Link to the album"
          onFocus={(event) => event.currentTarget.select()}
        />
      )}
      <button type="button" className="btn btn-primary" onClick={() => void copy()}>
        {state === "copied" ? "Link copied" : "Share"}
      </button>
    </>
  );
}

/**
 * An album's description, curators and statistics, with links to its leaderboard, map and
 * geotagging. Superusers also get a link to the album in Django admin.
 */
export function AlbumDetailsModal({ albumId, onClose }: { albumId: number; onClose: () => void }) {
  const { data: album, isPending, error, refetch } = useAlbumDetail(albumId);
  const { data: session } = useSession();
  const [showLeaderboard, setShowLeaderboard] = useState(false);
  const isSuperuser = session?.user?.permissions.is_superuser ?? false;

  const footer = album && (
    <>
      {isSuperuser && (
        <a
          href={`/admin/ajapaik/album/${album.id}/change/`}
          target="_blank"
          rel="noreferrer"
          className="btn btn-primary"
          title="Edit in admin"
        >
          {"\u03a0"}
        </a>
      )}
      <ShareButton albumId={album.id} />
      {album.stats.geotagged_photos > 0 && (
        <Link to={`/map?album=${album.id}`} className="btn btn-primary">
          Show on map
        </Link>
      )}
      <Link to={`/geotag?album=${album.id}`} className="btn btn-success">
        Geotag pictures
      </Link>
    </>
  );

  return (
    <Modal title={album?.name ?? "Album"} size="lg" onClose={onClose} footer={footer}>
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {album && (
          <>
            <div className="border-bottom pb-3 mb-3">
              {album.description && <p className="fw-bold mb-1">{album.description}</p>}
              <p className="fw-bold mb-1">
                Album curated by{" "}
                {album.curators.length === 0
                  ? "Ajapaik"
                  : album.curators.map((curator, index) => (
                      <span key={curator.id}>
                        {index > 0 && ", "}
                        <a href={curator.profile_url} target="_blank" rel="noreferrer">
                          {curator.display_name}
                        </a>
                      </span>
                    ))}
              </p>
              <button
                type="button"
                className="btn btn-link p-0 fw-bold"
                onClick={() => setShowLeaderboard(true)}
              >
                Contributors' leaderboard
              </button>
            </div>
            <AlbumSummary album={album} />
          </>
        )}
      </QueryStatus>
      {showLeaderboard && (
        <AlbumLeaderboardModal albumId={albumId} onClose={() => setShowLeaderboard(false)} />
      )}
    </Modal>
  );
}
