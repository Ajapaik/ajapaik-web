import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { GalleryPhoto } from "../../core/api/generated/types.gen";
import { galleryPhoto, photoDetail, session } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";

// jsdom has no layout; Leaflet needs a map size to know which markers are visible.
beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});

async function findMarker(title: string): Promise<HTMLElement> {
  return waitFor(() => {
    const marker = document.querySelector<HTMLElement>(`.leaflet-marker-icon[title="${title}"]`);
    if (!marker) {
      throw new Error(`No marker "${title}" on the map.`);
    }
    return marker;
  });
}

function located(photo: GalleryPhoto): GalleryPhoto {
  return {
    ...photo,
    work: { ...photo.work, location: { ...photo.work.location, lat: 58.38, lon: 26.72 } },
  };
}

it("shows the photos of the visible area on the map and in a list, and opens them over the map", async () => {
  const requests = mockApi({
    "/api/v2/me/": () => session(),
    "/api/v2/map/photos/": () => ({
      results: [located(galleryPhoto(7, "Town hall square"))],
      pagination: { limit: 1000, total: 1 },
    }),
    "/api/v2/photos/7/": () => photoDetail(7, "Town hall square in winter"),
  });
  const router = renderApp("/map?lat=58.38&lon=26.72&zoom=15&album=5");

  expect(await screen.findByRole("heading", { name: "1 photo in this area" })).toBeInTheDocument();
  const mapRequest = requests.find((url) => url.pathname === "/api/v2/map/photos/");
  expect(mapRequest?.searchParams.get("album")).toBe("5");
  expect(Number(mapRequest?.searchParams.get("sw_lat"))).toBeLessThanOrEqual(58.38);
  expect(Number(mapRequest?.searchParams.get("ne_lat"))).toBeGreaterThanOrEqual(58.38);

  const scrollIntoView = vi.spyOn(Element.prototype, "scrollIntoView");
  const panel = screen.getByRole("region", { name: "Photos on the map" });
  await userEvent.click(within(panel).getByRole("button", { name: "Hide photos" }));
  fireEvent.click(await findMarker("Town hall square"));

  const dialog = await screen.findByRole("dialog", { name: "Town hall square in winter" });
  expect(router.state.location.pathname).toBe("/map/7");
  // The marker's photo is highlighted and scrolled to in the reopened list, and so is its marker.
  const item = screen.getByRole("listitem", { current: true });
  expect(within(item).getByRole("link", { name: /Town hall square/ })).toBeInTheDocument();
  expect(scrollIntoView.mock.contexts).toContain(item);
  expect((await findMarker("Town hall square")).querySelector(".text-primary")).not.toBeNull();
  expect(within(dialog).getByRole("link", { name: "Geotag" })).toHaveAttribute(
    "href",
    "/geotag?photo=7",
  );
  expect(within(dialog).queryByRole("link", { name: "Show on map" })).not.toBeInTheDocument();

  await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(router.state.location.pathname).toBe("/map");
  expect(new URLSearchParams(router.state.location.search).get("album")).toBe("5");

  await userEvent.click(screen.getByRole("link", { name: /Town hall square/ }));
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/map/7");
});

it("hides and shows the photo panel over the map", async () => {
  mockApi({
    "/api/v2/me/": () => session(),
    "/api/v2/map/photos/": () => ({
      results: [located(galleryPhoto(7, "Town hall square"))],
      pagination: { limit: 1000, total: 1 },
    }),
  });
  renderApp("/map");

  const panel = await screen.findByRole("region", { name: "Photos on the map" });
  expect(await within(panel).findByRole("link", { name: /Town hall square/ })).toBeInTheDocument();
  await userEvent.click(within(panel).getByRole("button", { name: "Hide photos" }));
  expect(panel).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Show photos" }));
  expect(await screen.findByRole("region", { name: "Photos on the map" })).toBeInTheDocument();
});
