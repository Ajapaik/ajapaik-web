import type { CSSProperties, ReactNode } from "react";

type JustifiedGalleryProps<T> = {
  items: readonly T[];
  getKey: (item: T) => string | number;
  /** Width divided by height; tiles with an unknown ratio are 4:3. */
  getAspectRatio: (item: T) => number | null | undefined;
  renderItem: (item: T) => ReactNode;
  /** The smallest row height in pixels; rows grow taller to fill the width. */
  rowHeight?: number;
  className?: string;
};

const DEFAULT_ASPECT_RATIO = 4 / 3;
// Takes up the free space of the last row, so its tiles keep their row height instead of stretching.
const lastRowFiller: CSSProperties = { flex: "1000000 1 0px" };

/**
 * Tiles in rows of equal height that fill the width, like the legacy site's justifiedGallery.
 * Each tile grows in proportion to its aspect ratio, so all tiles in a row stay equally high.
 */
export function JustifiedGallery<T>({
  items,
  getKey,
  getAspectRatio,
  renderItem,
  rowHeight = 270,
  className,
}: JustifiedGalleryProps<T>) {
  return (
    <div className={`d-flex flex-wrap align-items-start gap-1${className ? ` ${className}` : ""}`}>
      {items.map((item) => {
        const ratio = getAspectRatio(item) || DEFAULT_ASPECT_RATIO;
        const style: CSSProperties = {
          flex: `${ratio} 1 ${Math.round(ratio * rowHeight)}px`,
          aspectRatio: ratio,
        };
        return (
          <div key={getKey(item)} className="position-relative overflow-hidden" style={style}>
            {renderItem(item)}
          </div>
        );
      })}
      <div style={lastRowFiller} aria-hidden="true" />
    </div>
  );
}
