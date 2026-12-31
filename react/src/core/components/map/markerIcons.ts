import { divIcon, icon as imageIcon, type DivIcon } from "leaflet";

import { locationOnIcon, navigationIcon } from "../../icons/material";
import cameraMarker from "../../icons/camera-marker.svg";
import iconStyles from "../Icon.module.css";

// The Icon component's mask as a DOM element, which Leaflet's divIcon takes. Setting the URL as a
// style property avoids quoting it in HTML; Vite inlines small SVGs as data URLs with quotes.
function maskedIcon(src: string, size: number, className: string, rotation = 0): HTMLElement {
  const icon = document.createElement("span");
  icon.className = `${iconStyles.icon} ${className}`;
  icon.style.setProperty("--icon-url", `url("${src}")`);
  icon.style.width = `${size}px`;
  icon.style.height = `${size}px`;
  if (rotation) {
    icon.style.transform = `rotate(${rotation}deg)`;
  }
  return icon;
}

const MARKER_SIZE = 28;
const HIGHLIGHTED_MARKER_SIZE = 42;
const PIN_SIZE = 40;

/**
 * A photo marker, as on the legacy map: an arrow in the view direction, or a location pin when the
 * direction is unknown. The highlighted photo's marker is bigger and orange.
 */
export function photoMarkerIcon(azimuth: number | null, highlighted = false): DivIcon {
  const size = highlighted ? HIGHLIGHTED_MARKER_SIZE : MARKER_SIZE;
  const color = highlighted ? "text-primary" : "text-dark";
  if (azimuth === null) {
    return divIcon({
      className: "",
      html: maskedIcon(locationOnIcon, size, color),
      iconSize: [size, size],
      iconAnchor: [size / 2, size - 2],
    });
  }
  return divIcon({
    className: "",
    html: maskedIcon(navigationIcon, size, color, azimuth),
    iconSize: [size, size],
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

/** Where the user placed a photo: the legacy geotagger's camera, its arrow at the location. */
export const cameraMarkerIcon = imageIcon({
  iconUrl: cameraMarker,
  iconSize: [24, 33],
  iconAnchor: [12, 33],
});
