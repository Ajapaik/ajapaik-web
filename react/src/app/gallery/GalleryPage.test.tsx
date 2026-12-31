import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { galleryPage, galleryPhoto, photoDetail } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";

it("shows an album's photos and opens a photo with its texts over the gallery", async () => {
  const requests = mockApi({
    "/api/v2/photos/": () =>
      galleryPage([galleryPhoto(7, "Town hall square")], { album: { id: 5, name: "Tartu" } }),
    "/api/v2/photos/7/": () => photoDetail(7, "Town hall square in winter"),
  });
  const router = renderApp("/photos?album=5");

  expect(await screen.findByRole("heading", { name: "Tartu" })).toBeInTheDocument();
  expect(
    requests.find((url) => url.pathname === "/api/v2/photos/")?.searchParams.get("album"),
  ).toBe("5");
  await userEvent.click(screen.getByRole("link", { name: /Town hall square/ }));

  const dialog = await screen.findByRole("dialog", { name: "Town hall square in winter" });
  expect(router.state.location).toMatchObject({ pathname: "/photos/7", search: "?album=5" });
  expect(await screen.findByText("J. Riet")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "ERM Fk 123" })).toHaveAttribute(
    "href",
    "https://example.com/fk-123",
  );
  expect(screen.getByRole("img", { name: "Town hall square in winter" })).toHaveAttribute(
    "src",
    "/iiif/3/7/full/!1024,1024/0/default.jpg",
  );

  await userEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(dialog).not.toBeInTheDocument();
  expect(router.state.location).toMatchObject({ pathname: "/photos", search: "?album=5" });
});

it("shows an error when a photo does not exist", async () => {
  mockApi({ "/api/v2/photos/": () => galleryPage([]) });
  renderApp("/photos/404");

  expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong while loading.");
  expect(screen.getByText("No photos found.")).toBeInTheDocument();
});
