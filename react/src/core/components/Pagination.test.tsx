import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { Pagination } from "./Pagination";

it("is hidden when everything fits on one page", () => {
  const { container } = render(
    <Pagination page={1} maxPage={1} onPageChange={vi.fn<(page: number) => void>()} />,
  );
  expect(container).toBeEmptyDOMElement();
});

it("moves between pages and disables the button at the first page", async () => {
  const onPageChange = vi.fn<(page: number) => void>();
  render(<Pagination page={1} maxPage={3} onPageChange={onPageChange} />);

  expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Next page" }));
  expect(onPageChange).toHaveBeenCalledWith(2);
});
