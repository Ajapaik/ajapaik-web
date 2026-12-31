import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { Modal } from "./Modal";

function renderModal() {
  const onClose = vi.fn<() => void>();
  render(
    <Modal title="Old town" onClose={onClose}>
      <p>Content</p>
    </Modal>,
  );
  return { onClose, dialog: screen.getByRole("dialog", { name: "Old town" }) };
}

it("opens as a modal dialog named by its title", () => {
  const { dialog } = renderModal();
  expect(dialog).toHaveAttribute("open");
  expect(document.body).toHaveClass("modal-open");
});

it("closes with the close button, Escape and a click outside the content", async () => {
  const { onClose, dialog } = renderModal();

  await userEvent.click(screen.getByRole("button", { name: "Close" }));
  fireEvent(dialog, new Event("cancel", { cancelable: true }));
  await userEvent.click(dialog);
  await userEvent.click(screen.getByText("Content"));

  expect(onClose).toHaveBeenCalledTimes(3);
});
