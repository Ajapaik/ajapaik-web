import { Link, Outlet, useSearchParams } from "react-router";

import { JustifiedGallery } from "../../core/components/JustifiedGallery";
import { Pagination } from "../../core/components/Pagination";
import { QueryStatus } from "../../core/components/QueryStatus";
import { readPositiveInt, withParams } from "../../core/searchParams";
import { PhotoCard } from "./PhotoCard";
import { usePhotoPage } from "./queries";

export function GalleryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get("q") ?? "";
  const album = readPositiveInt(searchParams, "album");
  const page = readPositiveInt(searchParams, "page", 1);
  const { data, isPending, error, refetch } = usePhotoPage({ q, album, page });
  const albumName = data?.album?.name;

  return (
    <>
      {album === undefined ? (
        <h1 className="visually-hidden">Photos</h1>
      ) : (
        <div className="d-flex flex-wrap align-items-baseline gap-3 px-2 py-2">
          <h1 className="h4 mb-0">{albumName ?? "Album"}</h1>
          <Link
            to={{
              pathname: "/photos",
              search: withParams(searchParams, { album: undefined, page: undefined }).toString(),
            }}
          >
            Show all photos
          </Link>
          <Link to={`/map?album=${album}`}>Show on map</Link>
          <Link to={`/geotag?album=${album}`}>Geotag</Link>
        </div>
      )}
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {data?.results.length === 0 && <p className="text-body-secondary p-3">No photos found.</p>}
        {data && (
          <JustifiedGallery
            items={data.results}
            getKey={(photo) => photo.id}
            getAspectRatio={(photo) => photo.media.aspect_ratio}
            renderItem={(photo) => <PhotoCard photo={photo} />}
          />
        )}
        {data && (
          <Pagination
            page={data.pagination.page}
            maxPage={data.pagination.max_page}
            label="Photo pages"
            onPageChange={(next) => setSearchParams(withParams(searchParams, { page: next }))}
          />
        )}
      </QueryStatus>
      <Outlet />
    </>
  );
}
