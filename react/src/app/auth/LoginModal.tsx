import { useState, type FormEvent } from "react";

import { formErrors } from "../../core/api/errors";
import type { Session } from "../../core/api/generated/types.gen";
import { InputFieldGroup } from "../../core/components/InputFieldGroup";
import { Modal } from "../../core/components/Modal";
import { useLoginMutation } from "./queries";

type LoginModalProps = {
  onClose: () => void;
  onSuccess: (session: Session) => void;
};

/** Log in with e-mail and password. Open it through `useLoginModal()`. */
export function LoginModal({ onClose, onSuccess }: LoginModalProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useLoginMutation();
  const errors = login.isError ? formErrors(login.error) : undefined;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    login.mutate({ email: email.trim(), password }, { onSuccess });
  }

  return (
    <Modal title="Log in" size="sm" onClose={onClose}>
      <form onSubmit={handleSubmit} noValidate>
        {errors && errors.form.length > 0 && (
          <div className="alert alert-danger py-2" role="alert">
            {errors.form.join(" ")}
          </div>
        )}
        <InputFieldGroup
          label="E-mail address"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          errors={errors?.fields.email}
          className="mb-3"
        />
        <InputFieldGroup
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          errors={errors?.fields.password}
          className="mb-3"
        />
        <button type="submit" className="btn btn-primary w-100" disabled={login.isPending}>
          Log in
        </button>
      </form>
    </Modal>
  );
}
