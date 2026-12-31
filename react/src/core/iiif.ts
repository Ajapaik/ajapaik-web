import type { Media } from "./api/generated/types.gen";

type IiifMedia = Pick<Media, "iiif_service_url" | "version">;

/**
 * An IIIF 3.0 Image API URL of the whole image, at most `maxSize` pixels wide and high, or full size.
 * `version` changes when the image is transformed, so it busts caches.
 */
export function iiifImageUrl(media: IiifMedia, maxSize?: number): string {
  const size = maxSize === undefined ? "max" : `!${maxSize},${maxSize}`;
  const url = `${media.iiif_service_url}/full/${size}/0/default.jpg`;
  return media.version ? `${url}?v=${encodeURIComponent(media.version)}` : url;
}

/** The size of the image scaled to fit `maxSize` without upscaling, or undefined if unknown. */
export function containedSize(
  media: Pick<Media, "width" | "height">,
  maxSize?: number,
): { width: number; height: number } | undefined {
  const { width, height } = media;
  if (!width || !height) {
    return undefined;
  }
  if (maxSize === undefined || (width <= maxSize && height <= maxSize)) {
    return { width, height };
  }
  const scale = maxSize / Math.max(width, height);
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}
