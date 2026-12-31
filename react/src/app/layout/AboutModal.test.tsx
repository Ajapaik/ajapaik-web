import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { albumPage, session } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";

it("shows general statistics and the Facebook link in the header", async () => {
  const requests = mockApi({
    "/api/v2/me/": () => session(),
    "/api/v2/albums/": () => albumPage([]),
    "/api/v2/statistics/": () => ({
      photos_count: 417,
      contributing_users_count: 3,
      photos_geotagged_count: 18,
      rephotos_count: 60,
      rephotographing_users_count: 2,
      photos_with_rephotos_count: 46,
      person_annotation_count: 5,
      person_annotation_count_with_person_album: 0,
      person_annotation_count_with_subject_data: 5,
    }),
  });
  renderApp("/");
  expect(screen.getByRole("link", { name: "Ajapaik on Facebook" })).toHaveAttribute(
    "href",
    "https://www.facebook.com/ajapaik",
  );
  expect(requests.some((url) => url.pathname === "/api/v2/statistics/")).toBe(false);

  await userEvent.click(screen.getByRole("button", { name: "About Ajapaik" }));
  const dialog = screen.getByRole("dialog", { name: "About Ajapaik" });
  expect(await within(dialog).findByText("417")).toBeInTheDocument();
  expect(dialog).toHaveTextContent("18 pictures have been put on the map by 3 users");
  expect(dialog).toHaveTextContent("person has been identified in 0 cases");
  await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(dialog).not.toBeInTheDocument();
});

it("shows an error and can retry loading statistics", async () => {
  let attempts = 0;
  mockApi({
    "/api/v2/me/": () => session(),
    "/api/v2/albums/": () => albumPage([]),
    "/api/v2/statistics/": () => {
      attempts += 1;
      return Response.json({ detail: "Not available" }, { status: 400 });
    },
  });
  renderApp("/");
  await userEvent.click(screen.getByRole("button", { name: "About Ajapaik" }));
  const dialog = screen.getByRole("dialog", { name: "About Ajapaik" });
  expect(await within(dialog).findByRole("alert")).toBeInTheDocument();
  await userEvent.click(within(dialog).getByRole("button", { name: "Try again" }));
  expect(attempts).toBe(2);
});
