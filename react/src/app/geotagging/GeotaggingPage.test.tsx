import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { GeotagResult, NextPhotoToGeotag } from "../../core/api/generated/types.gen";
import { photoDetail, session } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";

function nextPhoto(id: number, text: string): NextPhotoToGeotag {
  return {
    photo: photoDetail(id, text),
    geotagging: {
      geotagger_count: 2,
      geotagger_with_azimuth_count: 1,
      viewer_can_confirm_location: false,
    },
    progress: { user_seen_all: false, nothing_more_to_show: false },
  };
}

const geotagResult: GeotagResult = {
  geotag: {
    id: 1,
    created_at: "2026-12-31T00:00:00Z",
    location: { lat: 58.6, lon: 25, azimuth: 90, is_correct: true, azimuth_correct: true },
    author: null,
    origin: "game",
    type: "map",
  },
  points: 30,
  photo_location: { lat: 58.6, lon: 25, azimuth: 90 },
  geotagger_count: 3,
  feedback_message: "Looks right!",
  flip: null,
};

function mapElement(): HTMLElement {
  const map = document.querySelector<HTMLElement>(".leaflet-container");
  if (!map) {
    throw new Error("The map is not shown.");
  }
  return map;
}

// Leaflet drags on mouse events, which bubble from the map to the document where it listens.
function dragMap(dx: number, dy: number) {
  const map = mapElement();
  const button = { button: 0, which: 1 };
  fireEvent.mouseDown(map, { ...button, clientX: 400, clientY: 300 });
  fireEvent.mouseMove(map, { ...button, clientX: 400 + dx, clientY: 300 + dy });
  fireEvent.mouseUp(map, { ...button, clientX: 400 + dx, clientY: 300 + dy });
}

// A real click starts with a mousedown, which tells Leaflet that it is not the end of a drag.
function clickMap(clientX: number, clientY: number) {
  const map = mapElement();
  const point = { button: 0, which: 1, clientX, clientY };
  fireEvent.mouseDown(map, point);
  fireEvent.mouseUp(map, point);
  fireEvent.click(map, point);
}

beforeEach(() => {
  document.cookie = "csrftoken=token-123";
  // jsdom has no layout; Leaflet needs a map size to convert between pixels and coordinates.
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});

it("asks visitors to log in before geotagging", async () => {
  mockApi({ "/api/v2/me/": () => session() });
  renderApp("/geotag");

  expect(
    await screen.findByText("Log in to show on a map where historic photos were taken."),
  ).toBeInTheDocument();
  await userEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("dialog", { name: "Log in" })).toBeInTheDocument();
});

it("geotags a photo with its view direction, takes feedback and shows the next photo", async () => {
  const geotags: unknown[] = [];
  const feedback: unknown[] = [];
  const requests = mockApi({
    "/api/v2/me/": () => session("Mari Maasikas"),
    "/api/v2/geotagging/next-photo/": () =>
      geotags.length === 0 ? nextPhoto(7, "Town hall square") : nextPhoto(8, "Stone bridge"),
    "/api/v2/photos/7/geotags/": async (_url, request) => {
      geotags.push(await request.json());
      return Response.json(geotagResult, { status: 201 });
    },
    "/api/v2/photos/7/difficulty-feedback/": async (_url, request) => {
      feedback.push(await request.json());
      return Response.json({ level: 2, suggestion_level: 2 }, { status: 201 });
    },
  });
  renderApp("/geotag?album=5");

  expect(await screen.findByRole("heading", { name: "Town hall square" })).toBeInTheDocument();
  expect(
    requests
      .find((url) => url.pathname === "/api/v2/geotagging/next-photo/")
      ?.searchParams.get("album"),
  ).toBe("5");
  expect(screen.getByText("2 people have geotagged this photo.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

  dragMap(-50, 40);
  expect(
    await screen.findByText(
      "Click the map in the direction the photographer faced, or save the location only.",
    ),
  ).toBeInTheDocument();
  // North of the camera, which stays in the middle of the map.
  clickMap(400, 100);
  expect(
    await screen.findByText(
      "The photographer faced 0°. Click the map again to change the direction.",
    ),
  ).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByText("You earned 30 points.")).toBeInTheDocument();
  expect(screen.getByTitle("Your location")).toBeInTheDocument();
  expect(screen.getByText("Looks right!")).toBeInTheDocument();
  expect(screen.getByText("3 people have geotagged this photo.")).toBeInTheDocument();
  expect(geotags).toEqual([
    expect.objectContaining({
      origin: "game",
      type: "map",
      map_type: "open_street_map",
      azimuth: 0,
      // Dragging the map left and down moved the camera east and north of the start.
      lat: expect.toSatisfy((lat: number) => lat > 58.6),
      lon: expect.toSatisfy((lon: number) => lon > 25),
      azimuth_line_end: { lat: expect.any(Number), lon: expect.any(Number) },
    }),
  ]);

  await userEvent.click(screen.getByRole("button", { name: "Somewhat" }));
  expect(await screen.findByText("Thank you for the feedback.")).toBeInTheDocument();
  expect(feedback).toEqual([{ level: 2 }]);

  await userEvent.click(screen.getByRole("button", { name: "Next photo" }));
  expect(await screen.findByRole("heading", { name: "Stone bridge" })).toBeInTheDocument();
  expect(screen.queryByTitle("Your location")).not.toBeInTheDocument();
});

it("skips a photo", async () => {
  let skipped = false;
  mockApi({
    "/api/v2/me/": () => session("Mari Maasikas"),
    "/api/v2/geotagging/next-photo/": () =>
      skipped ? nextPhoto(8, "Stone bridge") : nextPhoto(7, "Town hall square"),
    "/api/v2/photos/7/geotagging-skips/": () => {
      skipped = true;
      return new Response(null, { status: 204 });
    },
  });
  renderApp("/geotag");

  await userEvent.click(await screen.findByRole("button", { name: "Skip" }));
  expect(await screen.findByRole("heading", { name: "Stone bridge" })).toBeInTheDocument();
  expect(skipped).toBe(true);
});
