import { useState, type ReactNode } from "react";

import { LoginModal } from "./LoginModal";
import { LoginModalContext, type LoginOptions } from "./loginContext";

/** Provides `useLoginModal()`; the single login modal of the app is rendered here. */
export function LoginModalProvider({ children }: { children: ReactNode }) {
  const [openOptions, setOpenOptions] = useState<LoginOptions | null>(null);
  const [context] = useState(() => ({
    openLogin: (options: LoginOptions = {}) => setOpenOptions(options),
  }));

  return (
    <LoginModalContext value={context}>
      {children}
      {openOptions && (
        <LoginModal
          onClose={() => setOpenOptions(null)}
          onSuccess={(session) => {
            setOpenOptions(null);
            openOptions.onSuccess?.(session);
          }}
        />
      )}
    </LoginModalContext>
  );
}
