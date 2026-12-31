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

it("stacks: closing the top modal keeps the one below open and the page locked", () => {
  const { rerender } = render(
    <Modal title="Photo" onClose={() => {}}>
      <p>Photo</p>
    </Modal>,
  );
  const onCloseLogin = vi.fn<() => void>();
  const stack = (withLogin: boolean) => (
    <>
      <Modal title="Photo" onClose={() => {}}>
        <p>Photo</p>
      </Modal>
      {withLogin && (
        <Modal title="Log in" onClose={onCloseLogin}>
          <p>Form</p>
        </Modal>
      )}
    </>
  );
  rerender(stack(true));
  const login = screen.getByRole("dialog", { name: "Log in" });

  fireEvent(login, new Event("cancel", { cancelable: true }));
  expect(onCloseLogin).toHaveBeenCalledOnce();
  rerender(stack(false));

  expect(screen.getByRole("dialog", { name: "Photo" })).toHaveAttribute("open");
  expect(document.body).toHaveClass("modal-open");
  rerender(<></>);
  expect(document.body).not.toHaveClass("modal-open");
});
