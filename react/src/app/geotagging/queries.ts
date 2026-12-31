import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import {
  geotaggingNextPhotoRetrieve,
  photosDifficultyFeedbackCreate,
  photosGeotagConfirmationsCreate,
  photosGeotaggingRetrieve,
  photosGeotaggingSkipsCreate,
  photosGeotagsCreate,
} from "../../core/api/generated/sdk.gen";
import type {
  DifficultyFeedbackRequestLevelEnum,
  NewGeotagRequest,
} from "../../core/api/generated/types.gen";
import { responseData } from "../../core/api/request";

/**
 * The next photo of the geotagging game. Every `round` asks the server for a new photo; the same
 * round is never fetched again, so the photo does not change while the user is placing it.
 */
export function useNextPhotoToGeotag(album: number | undefined, round: number) {
  return useQuery({
    queryKey: ["geotagging", "next-photo", { album, round }],
    queryFn: ({ signal }) =>
      responseData(geotaggingNextPhotoRetrieve({ query: { album }, signal })),
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
}

/** How many people have geotagged a photo and whether the user may confirm its location. */
export function usePhotoGeotaggingState(photoId: number) {
  return useQuery({
    queryKey: ["geotagging", "state", photoId],
    queryFn: ({ signal }) =>
      responseData(photosGeotaggingRetrieve({ path: { photo_id: photoId }, signal })),
  });
}

// A new geotag or confirmation can move the photo, which shows on the map, in the gallery and in its details.
function refreshPhotoLocation(queryClient: QueryClient, photoId: number): void {
  void queryClient.invalidateQueries({ queryKey: ["photo", photoId] });
  void queryClient.invalidateQueries({ queryKey: ["geotagging", "state", photoId] });
  void queryClient.invalidateQueries({ queryKey: ["map-photos"] });
  void queryClient.invalidateQueries({ queryKey: ["photos"] });
}

export function useAddGeotag(photoId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (geotag: NewGeotagRequest) =>
      responseData(photosGeotagsCreate({ path: { photo_id: photoId }, body: geotag })),
    onSuccess: () => refreshPhotoLocation(queryClient, photoId),
  });
}

export function useConfirmLocation(photoId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      responseData(photosGeotagConfirmationsCreate({ path: { photo_id: photoId } })),
    onSuccess: () => refreshPhotoLocation(queryClient, photoId),
  });
}

export function useSkipPhoto() {
  return useMutation({
    mutationFn: (photoId: number) =>
      responseData(photosGeotaggingSkipsCreate({ path: { photo_id: photoId } })),
  });
}

export function useDifficultyFeedback(photoId: number) {
  return useMutation({
    mutationFn: (level: DifficultyFeedbackRequestLevelEnum) =>
      responseData(
        photosDifficultyFeedbackCreate({ path: { photo_id: photoId }, body: { level } }),
      ),
  });
}
