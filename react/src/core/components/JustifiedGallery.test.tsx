import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { JustifiedGallery } from "./JustifiedGallery";

it("sizes tiles by aspect ratio, using 4:3 when it is unknown", () => {
  const items = [
    { id: 1, ratio: 2 },
    { id: 2, ratio: null },
  ];
  render(
    <JustifiedGallery
      items={items}
      getKey={(item) => item.id}
      getAspectRatio={(item) => item.ratio}
      renderItem={(item) => <span>tile {item.id}</span>}
      rowHeight={100}
    />,
  );

  const wide = screen.getByText("tile 1").parentElement;
  const unknown = screen.getByText("tile 2").parentElement;
  expect(wide).toHaveStyle({ flexGrow: "2", flexBasis: "200px", aspectRatio: "2" });
  expect(unknown).toHaveStyle({ flexBasis: "133px" });
});
