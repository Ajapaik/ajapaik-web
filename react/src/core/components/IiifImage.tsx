import type { Media } from "../api/generated/types.gen";
import { containedSize, iiifImageUrl } from "../iiif";

type IiifImageProps = {
  media: Media;
  alt: string;
  /** Longest side in pixels; the full image if omitted. */
  maxSize?: number;
  className?: string;
  loading?: "lazy" | "eager";
};

/** An image served through IIIF, with its size set to avoid layout shifts. */
export function IiifImage({ media, alt, maxSize, className, loading = "lazy" }: IiifImageProps) {
  const size = containedSize(media, maxSize);
  return (
    <img
      src={iiifImageUrl(media, maxSize)}
      alt={alt}
      width={size?.width}
      height={size?.height}
      className={className}
      loading={loading}
      decoding="async"
    />
  );
}
