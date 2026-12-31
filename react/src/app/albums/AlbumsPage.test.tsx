import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, onTestFinished } from "vitest";

import { albumCard, albumPage } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";

it("lists albums linking to their photos and searches them", async () => {
  const requests = mockApi({
    "/api/v2/albums/": (url) =>
      albumPage(
        url.searchParams.get("q") === "narva"
          ? [albumCard(2, "Narva", 1)]
          : [albumCard(1, "Tartu", 12), albumCard(2, "Narva", 1)],
      ),
  });
  renderApp("/");

  const tartu = await screen.findByRole("link", { name: /Tartu/ });
  expect(tartu).toHaveAttribute("href", "/photos?album=1");
  expect(within(tartu).getByText("12 photos")).toBeInTheDocument();
  expect(screen.getByText("1 photo")).toBeInTheDocument();

  await userEvent.type(screen.getByRole("searchbox", { name: "Search albums" }), "narva{Enter}");

  expect(await screen.findByRole("link", { name: /Narva/ })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Tartu/ })).not.toBeInTheDocument();
  expect(requests.at(-1)?.searchParams.get("q")).toBe("narva");
});

// jsdom has no matchMedia; without it the app assumes a touch screen.
function stubCanHover(canHover: boolean) {
  const matchMedia = (query: string) => ({
    matches: canHover,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  });
  Object.defineProperty(window, "matchMedia", { value: matchMedia, configurable: true });
  onTestFinished(() => {
    Reflect.deleteProperty(window, "matchMedia");
  });
}

it("shows album actions on hover, and the map only for albums with geotagged photos", async () => {
  stubCanHover(true);
  const geotagged = { ...albumCard(1, "Tartu", 12) };
  geotagged.stats = { ...geotagged.stats, geotagged_photos: 3 };
  mockApi({ "/api/v2/albums/": () => albumPage([geotagged, albumCard(2, "Narva", 1)]) });
  renderApp("/");

  const tartu = (await screen.findByRole("heading", { name: "Tartu" })).closest(".h-100");
  if (!(tartu instanceof HTMLElement)) {
    throw new Error("No Tartu tile.");
  }
  expect(screen.queryByRole("link", { name: "Geotag photos" })).not.toBeInTheDocument();

  fireEvent.mouseEnter(tartu);
  expect(within(tartu).getByRole("link", { name: "Geotag photos" })).toHaveAttribute(
    "href",
    "/geotag?album=1",
  );
  expect(within(tartu).getByRole("link", { name: "Show on map" })).toHaveAttribute(
    "href",
    "/map?album=1",
  );
  fireEvent.mouseLeave(tartu);
  expect(within(tartu).queryByRole("link", { name: "Geotag photos" })).not.toBeInTheDocument();
});

it("always shows album actions on touch screens", async () => {
  stubCanHover(false);
  mockApi({ "/api/v2/albums/": () => albumPage([albumCard(2, "Narva", 1)]) });
  renderApp("/");

  expect(await screen.findByRole("link", { name: "Geotag photos" })).toHaveAttribute(
    "href",
    "/geotag?album=2",
  );
  expect(screen.queryByRole("link", { name: "Show on map" })).not.toBeInTheDocument();
});
