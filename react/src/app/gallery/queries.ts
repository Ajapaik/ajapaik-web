import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { photosList } from "../../core/api/generated/sdk.gen";
import { responseData } from "../../core/api/request";

type PhotoPageQuery = { q: string; album?: number; page: number };

export function usePhotoPage({ q, album, page }: PhotoPageQuery) {
  return useQuery({
    queryKey: ["photos", { q, album, page }],
    queryFn: ({ signal }) => responseData(photosList({ query: { q, album, page }, signal })),
    placeholderData: keepPreviousData,
  });
}
