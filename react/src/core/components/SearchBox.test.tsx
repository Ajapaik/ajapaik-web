import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { SearchBox } from "./SearchBox";

it("searches the trimmed text on submit and follows a new value", async () => {
  const onSearch = vi.fn<(value: string) => void>();
  const { rerender } = render(<SearchBox value="" label="Search photos" onSearch={onSearch} />);
  const input = screen.getByRole("searchbox", { name: "Search photos" });

  await userEvent.type(input, "  Tartu {Enter}");
  expect(onSearch).toHaveBeenCalledWith("Tartu");

  rerender(<SearchBox value="Narva" label="Search photos" onSearch={onSearch} />);
  expect(input).toHaveValue("Narva");
});
