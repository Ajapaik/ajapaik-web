import { createContext, useContext } from "react";

import type { Session } from "../../core/api/generated/types.gen";
import { useSession } from "./queries";

export type LoginOptions = {
  /** Called after the user has logged in, e.g. to continue the action that needed it. */
  onSuccess?: (session: Session) => void;
};

type LoginModalContextValue = {
  openLogin: (options?: LoginOptions) => void;
};

export const LoginModalContext = createContext<LoginModalContextValue | null>(null);

/**
 * Opens the app's login modal, which `LoginModalProvider` renders over everything else.
 * `requireLogin(action)` runs the action at once for logged-in users and after logging in for others.
 */
export function useLoginModal() {
  const context = useContext(LoginModalContext);
  if (!context) {
    throw new Error("useLoginModal() needs a LoginModalProvider.");
  }
  const { data: session } = useSession();
  const { openLogin } = context;
  function requireLogin(action: (session: Session) => void): void {
    if (session?.user) {
      action(session);
    } else {
      openLogin({ onSuccess: action });
    }
  }
  return { openLogin, requireLogin };
}
