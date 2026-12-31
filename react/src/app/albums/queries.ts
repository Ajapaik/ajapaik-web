import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { albumsList } from "../../core/api/generated/sdk.gen";
import { responseData } from "../../core/api/request";

type AlbumPageQuery = { q: string; page: number };

export function useAlbumPage({ q, page }: AlbumPageQuery) {
  return useQuery({
    queryKey: ["albums", { q, page }],
    queryFn: ({ signal }) => responseData(albumsList({ query: { q, page }, signal })),
    placeholderData: keepPreviousData,
  });
}
