import { useQuery } from "@tanstack/react-query";

import { photosRetrieve } from "../../core/api/generated/sdk.gen";
import { responseData } from "../../core/api/request";

export function usePhotoDetail(photoId: number) {
  return useQuery({
    queryKey: ["photo", photoId],
    queryFn: ({ signal }) =>
      responseData(photosRetrieve({ path: { photo_id: photoId }, signal })),
  });
}
