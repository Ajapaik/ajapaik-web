import { Link, Outlet, useSearchParams } from "react-router";

import { Pagination } from "../../core/components/Pagination";
import { QueryStatus } from "../../core/components/QueryStatus";
import { SearchBox } from "../../core/components/SearchBox";
import { readPositiveInt, withParams } from "../../core/searchParams";
import { PhotoCard } from "./PhotoCard";
import { usePhotoPage } from "./queries";

export function GalleryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get("q") ?? "";
  const album = readPositiveInt(searchParams, "album");
  const page = readPositiveInt(searchParams, "page", 1);
  const { data, isPending, error, refetch } = usePhotoPage({ q, album, page });

  return (
    <>
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-3 mb-4">
        <div>
          <h1 className="h3 mb-0">{data?.album?.name ?? "Photos"}</h1>
          {album !== undefined && (
            <Link
              to={{
                pathname: "/photos",
                search: withParams(searchParams, { album: undefined, page: undefined }).toString(),
              }}
            >
              Show all photos
            </Link>
          )}
        </div>
        <SearchBox
          value={q}
          label="Search photos"
          placeholder="Search photos"
          onSearch={(value) =>
            setSearchParams(withParams(searchParams, { q: value, page: undefined }))
          }
        />
      </div>
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {data?.results.length === 0 && <p className="text-body-secondary">No photos found.</p>}
        <div className="row row-cols-2 row-cols-md-3 row-cols-lg-4 row-cols-xl-6 g-3">
          {data?.results.map((photo) => (
            <div key={photo.id} className="col">
              <PhotoCard photo={photo} />
            </div>
          ))}
        </div>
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
