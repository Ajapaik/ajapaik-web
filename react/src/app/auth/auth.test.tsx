import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { Session } from "../../core/api/generated/types.gen";
import { createQueryClient } from "../../core/api/queryClient";
import { Modal } from "../../core/components/Modal";
import { session } from "../../test/fixtures";
import { mockApi } from "../../test/mockApi";
import { renderApp } from "../../test/renderApp";
import { useLoginModal } from "./loginContext";
import { LoginModalProvider } from "./LoginModalProvider";

const WRONG_CREDENTIALS = "The e-mail address and/or password you specified are not correct.";

function mockAuthApi() {
  let current = session();
  const logins: { body: unknown; csrfToken: string | null }[] = [];
  mockApi({
    "/api/v2/me/": () => current,
    "/api/v2/auth/login/": async (_url, request) => {
      const body = (await request.json()) as { password: string };
      logins.push({ body, csrfToken: request.headers.get("X-CSRFToken") });
      if (body.password !== "secret") {
        return Response.json({ non_field_errors: [WRONG_CREDENTIALS] }, { status: 400 });
      }
      current = session("Mari Maasikas");
      return current;
    },
    "/api/v2/auth/logout/": () => {
      current = session();
      return current;
    },
  });
  return logins;
}

async function logIn(password: string) {
  const dialog = await screen.findByRole("dialog", { name: "Log in" });
  const emailInput = within(dialog).getByLabelText("E-mail address");
  const passwordInput = within(dialog).getByLabelText("Password");
  await userEvent.clear(emailInput);
  await userEvent.clear(passwordInput);
  await userEvent.type(emailInput, "mari@example.com");
  await userEvent.type(passwordInput, password);
  await userEvent.click(within(dialog).getByRole("button", { name: "Log in" }));
  return dialog;
}

beforeEach(() => {
  document.cookie = "csrftoken=token-123";
});

it("logs in from the header with the CSRF token, shows errors and logs out", async () => {
  const logins = mockAuthApi();
  renderApp("/");

  await userEvent.click(await screen.findByRole("button", { name: "Log in" }));
  const dialog = await logIn("wrong");
  expect(await within(dialog).findByRole("alert")).toHaveTextContent(WRONG_CREDENTIALS);

  await logIn("secret");
  expect(await screen.findByText("Mari Maasikas")).toBeInTheDocument();
  expect(dialog).not.toBeInTheDocument();
  expect(logins.at(-1)).toEqual({
    body: { email: "mari@example.com", password: "secret" },
    csrfToken: "token-123",
  });

  await userEvent.click(screen.getByRole("button", { name: "Log out" }));
  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  expect(screen.queryByText("Mari Maasikas")).not.toBeInTheDocument();
});

function PhotoWithLike({ onLike }: { onLike: (session: Session) => void }) {
  const { requireLogin } = useLoginModal();
  return (
    <Modal title="Photo" onClose={() => {}}>
      <button type="button" onClick={() => requireLogin(onLike)}>
        Like
      </button>
    </Modal>
  );
}

it("asks to log in over another modal and then continues the action", async () => {
  mockAuthApi();
  const onLike = vi.fn<(session: Session) => void>();
  render(
    <QueryClientProvider client={createQueryClient()}>
      <LoginModalProvider>
        <PhotoWithLike onLike={onLike} />
      </LoginModalProvider>
    </QueryClientProvider>,
  );
  const photo = screen.getByRole("dialog", { name: "Photo" });

  await userEvent.click(within(photo).getByRole("button", { name: "Like" }));
  const login = await screen.findByRole("dialog", { name: "Log in" });
  fireEvent(login, new Event("cancel", { cancelable: true }));
  expect(login).not.toBeInTheDocument();
  expect(photo).toHaveAttribute("open");
  expect(onLike).not.toHaveBeenCalled();

  await userEvent.click(within(photo).getByRole("button", { name: "Like" }));
  await logIn("secret");
  await vi.waitFor(() => expect(onLike).toHaveBeenCalledOnce());
  expect(onLike.mock.calls[0]?.[0].user?.display_name).toBe("Mari Maasikas");
  expect(screen.queryByRole("dialog", { name: "Log in" })).not.toBeInTheDocument();
  expect(photo).toHaveAttribute("open");
  expect(document.body).toHaveClass("modal-open");

  await userEvent.click(within(photo).getByRole("button", { name: "Like" }));
  expect(onLike).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("dialog", { name: "Log in" })).not.toBeInTheDocument();
});
