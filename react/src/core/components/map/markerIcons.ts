import { divIcon, type DivIcon } from "leaflet";

import { locationOnIcon, navigationIcon } from "../../icons/material";
import iconStyles from "../Icon.module.css";

// Leaflet renders marker icons as HTML strings, so these use Bootstrap classes and the Icon mask.
function maskedIcon(src: string, size: number, className: string, rotation = 0): string {
  const style = `--icon-url:url('${src}');width:${size}px;height:${size}px;transform:rotate(${rotation}deg)`;
  return `<span class="${iconStyles.icon} ${className}" style="${style}"></span>`;
}

const PHOTO_DOT_SIZE = 16;
const ARROW_SIZE = 28;
const PIN_SIZE = 40;

/** A photo marker: an arrow in the view direction, or a dot when the direction is unknown. */
export function photoMarkerIcon(azimuth: number | null): DivIcon {
  if (azimuth === null) {
    return divIcon({
      className: "",
      html: `<span class="d-block rounded-circle bg-primary border border-2 border-white shadow" style="width:${PHOTO_DOT_SIZE}px;height:${PHOTO_DOT_SIZE}px"></span>`,
      iconSize: [PHOTO_DOT_SIZE, PHOTO_DOT_SIZE],
    });
  }
  return divIcon({
    className: "",
    html: maskedIcon(navigationIcon, ARROW_SIZE, "text-primary", azimuth),
    iconSize: [ARROW_SIZE, ARROW_SIZE],
  });
}

const clusterIcons = new Map<number, DivIcon>();

/** A cluster marker with the number of photos in it. */
export function clusterMarkerIcon(count: number): DivIcon {
  const cached = clusterIcons.get(count);
  if (cached) {
    return cached;
  }
  const size = count < 10 ? 32 : count < 100 ? 40 : 48;
  const icon = divIcon({
    className: "",
    html: `<span class="d-flex align-items-center justify-content-center rounded-circle bg-primary text-dark fw-bold border border-3 border-white shadow" style="width:${size}px;height:${size}px">${count}</span>`,
    iconSize: [size, size],
  });
  clusterIcons.set(count, icon);
  return icon;
}

/** A location pin, e.g. for a suggested location; `color` is a Bootstrap theme colour. */
export function pinMarkerIcon(color: "danger" | "success"): DivIcon {
  return divIcon({
    className: "",
    html: maskedIcon(locationOnIcon, PIN_SIZE, `text-${color}`),
    iconSize: [PIN_SIZE, PIN_SIZE],
    iconAnchor: [PIN_SIZE / 2, PIN_SIZE - 2],
  });
}
