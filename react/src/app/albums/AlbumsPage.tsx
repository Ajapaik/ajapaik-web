import { useSearchParams } from "react-router";

import { JustifiedGallery } from "../../core/components/JustifiedGallery";
import { Pagination } from "../../core/components/Pagination";
import { QueryStatus } from "../../core/components/QueryStatus";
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
      <h1 className="visually-hidden">Albums</h1>
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {data?.results.length === 0 && <p className="text-body-secondary p-3">No albums found.</p>}
        {data && (
          <JustifiedGallery
            items={data.results}
            getKey={(album) => album.id}
            getAspectRatio={(album) => album.cover?.media.aspect_ratio}
            renderItem={(album) => <AlbumCard album={album} />}
          />
        )}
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
