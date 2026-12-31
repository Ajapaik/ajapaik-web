import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import type { AlbumDetail, Session } from "../../core/api/generated/types.gen";
import { albumCard, albumPage, session } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";

function albumDetail(overrides: Partial<AlbumDetail> = {}): AlbumDetail {
  return {
    id: 1,
    name: "Tartu",
    description: "Old Tartu",
    type: "curated",
    film_stills: false,
    cover: null,
    location: null,
    curators: [],
    stats: {
      photos: 4,
      geotagged_photos: 4,
      rephotos: 2,
      comments: 0,
      geotaggers: 3,
      rephotographers: 1,
      rephotographed_photos: 1,
      similar_photos: 0,
      confirmed_similar_photos: 0,
    },
    nearby_albums: [{ id: 2, name: "Narva" }],
    viewer: { geotagged_photos: 1, rephotos: 0, rephotographed_photos: 0 },
    ...overrides,
  };
}

function superuser(): Session {
  const base = session("Admin");
  if (!base.user) {
    throw new Error("No user.");
  }
  return {
    ...base,
    user: { ...base.user, permissions: { ...base.user.permissions, is_superuser: true } },
  };
}

async function openDetails(detail: AlbumDetail, currentSession: Session): Promise<HTMLElement> {
  mockApi({
    "/api/v2/me/": () => currentSession,
    "/api/v2/albums/": () => albumPage([albumCard(1, "Tartu", 4)]),
    "/api/v2/albums/1/": () => detail,
    "/api/v2/albums/1/leaderboard/": () => ({
      results: [
        { position: 1, score: 120, user: { id: 9, display_name: "Mari", profile_url: "/user/9/" } },
      ],
      me: { position: 4, score: 10 },
      album: { id: 1, name: "Tartu" },
    }),
  });
  renderApp("/");
  // The album actions show on hover.
  await userEvent.hover(await screen.findByRole("heading", { name: "Tartu" }));
  await userEvent.click(await screen.findByRole("button", { name: "Album details" }));
  return screen.findByRole("dialog", { name: "Tartu" });
}

it("shows an album's curators, statistics and actions", async () => {
  const dialog = await openDetails(albumDetail(), session("Mari Maasikas"));

  expect(await within(dialog).findByText("Old Tartu")).toBeInTheDocument();
  expect(within(dialog).getByText("Album curated by Ajapaik")).toBeInTheDocument();
  expect(
    within(dialog).getByText(
      "Album has 4 historic pictures, 3 users have put all the pictures on the map.",
    ),
  ).toBeInTheDocument();
  expect(
    within(dialog).getByText("You have made a location suggestion for 1 picture in this album."),
  ).toBeInTheDocument();
  expect(
    within(dialog).getByText("1 user has made 2 rephotographs for 1 picture in the album."),
  ).toBeInTheDocument();
  expect(within(dialog).getByRole("link", { name: "Narva" })).toHaveAttribute(
    "href",
    "/photos?album=2",
  );
  expect(within(dialog).getByRole("link", { name: "Show on map" })).toHaveAttribute(
    "href",
    "/map?album=1",
  );
  expect(within(dialog).getByRole("link", { name: "Geotag pictures" })).toHaveAttribute(
    "href",
    "/geotag?album=1",
  );
  expect(within(dialog).queryByTitle("Edit in admin")).not.toBeInTheDocument();
});

it("links superusers to the album in admin and hides the map without geotagged photos", async () => {
  const stats = { ...albumDetail().stats, geotagged_photos: 0 };
  const dialog = await openDetails(albumDetail({ stats }), superuser());

  expect(await within(dialog).findByTitle("Edit in admin")).toHaveAttribute(
    "href",
    "/admin/ajapaik/album/1/change/",
  );
  expect(within(dialog).queryByRole("link", { name: "Show on map" })).not.toBeInTheDocument();
});

it("copies a link to the album", async () => {
  const dialog = await openDetails(albumDetail(), session());
  const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue();
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

  await userEvent.click(await within(dialog).findByRole("button", { name: "Share" }));

  expect(await within(dialog).findByRole("button", { name: "Link copied" })).toBeInTheDocument();
  expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/photos?album=1`);
});

it("opens the leaderboard over the details and closes only the leaderboard", async () => {
  const dialog = await openDetails(albumDetail(), session());

  await userEvent.click(
    await within(dialog).findByRole("button", { name: "Contributors' leaderboard" }),
  );
  const leaderboard = await screen.findByRole("dialog", {
    name: "Contributors' leaderboard: Tartu",
  });
  expect(await within(leaderboard).findByRole("link", { name: "Mari" })).toBeInTheDocument();
  expect(within(leaderboard).getByText("You are number 4 with 10 points.")).toBeInTheDocument();

  await userEvent.click(within(leaderboard).getByRole("button", { name: "Close" }));
  expect(leaderboard).not.toBeInTheDocument();
  expect(dialog).toBeInTheDocument();
});
