import { useSearchParams } from "react-router";

import { Pagination } from "../../core/components/Pagination";
import { QueryStatus } from "../../core/components/QueryStatus";
import { SearchBox } from "../../core/components/SearchBox";
import { readPositiveInt, withParams } from "../../core/searchParams";
import { AlbumCard } from "./AlbumCard";
import { useAlbumPage } from "./queries";

export function AlbumsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get("q") ?? "";
  const page = readPositiveInt(searchParams, "page", 1);
  const { data, isPending, error, refetch } = useAlbumPage({ q, page });

  return (
    <>
      <div className="d-flex flex-wrap align-items-center justify-content-between gap-3 mb-4">
        <h1 className="h3 mb-0">Albums</h1>
        <SearchBox
          value={q}
          label="Search albums"
          placeholder="Search albums"
          onSearch={(value) =>
            setSearchParams(withParams(searchParams, { q: value, page: undefined }))
          }
        />
      </div>
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {data?.results.length === 0 && <p className="text-body-secondary">No albums found.</p>}
        <div className="row row-cols-2 row-cols-md-3 row-cols-lg-4 row-cols-xl-5 g-3">
          {data?.results.map((album) => (
            <div key={album.id} className="col">
              <AlbumCard album={album} />
            </div>
          ))}
        </div>
        {data && (
          <Pagination
            page={data.pagination.page}
            maxPage={data.pagination.max_page}
            label="Album pages"
            onPageChange={(next) => setSearchParams(withParams(searchParams, { page: next }))}
          />
        )}
      </QueryStatus>
    </>
  );
}
