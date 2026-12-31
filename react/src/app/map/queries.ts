import { keepPreviousData, skipToken, useQuery } from "@tanstack/react-query";

import { mapPhotosList } from "../../core/api/generated/sdk.gen";
import { responseData } from "../../core/api/request";

/** The visible map area, as the API takes it. */
export type MapBounds = { sw_lat: number; sw_lon: number; ne_lat: number; ne_lon: number };

/** Geotagged photos in the visible map area, optionally only from one album. */
export function useMapPhotos(bounds: MapBounds | null, album?: number) {
  return useQuery({
    queryKey: ["map-photos", { bounds, album }],
    queryFn: bounds
      ? ({ signal }) => responseData(mapPhotosList({ query: { ...bounds, album }, signal }))
      : skipToken,
    placeholderData: keepPreviousData,
  });
}
