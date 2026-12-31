import { keepPreviousData, useQuery } from "@tanstack/react-query";

import {
  albumsLeaderboardRetrieve,
  albumsList,
  albumsRetrieve,
} from "../../core/api/generated/sdk.gen";
import { responseData } from "../../core/api/request";

type AlbumPageQuery = { q: string; page: number };

export function useAlbumPage({ q, page }: AlbumPageQuery) {
  return useQuery({
    queryKey: ["albums", { q, page }],
    queryFn: ({ signal }) => responseData(albumsList({ query: { q, page }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useAlbumDetail(albumId: number) {
  return useQuery({
    queryKey: ["album", albumId],
    queryFn: ({ signal }) => responseData(albumsRetrieve({ path: { album_id: albumId }, signal })),
  });
}

export function useAlbumLeaderboard(albumId: number) {
  return useQuery({
    queryKey: ["album", albumId, "leaderboard"],
    queryFn: ({ signal }) =>
      responseData(albumsLeaderboardRetrieve({ path: { album_id: albumId }, signal })),
  });
}
