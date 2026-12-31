import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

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
