import { Icon } from "../../core/components/Icon";
import { accountCircleIcon, logoutIcon } from "../../core/icons/material";
import { useLoginModal } from "./loginContext";
import { useLogoutMutation, useSession } from "./queries";

/** The header's log in button, or the user's name and a log out button. */
export function UserMenu() {
  const { data: session } = useSession();
  const { openLogin } = useLoginModal();
  const logout = useLogoutMutation();

  if (!session) {
    return null;
  }
  if (!session.user) {
    return (
      <button
        type="button"
        className="btn btn-outline-primary btn-sm d-flex align-items-center gap-1"
        onClick={() => openLogin()}
      >
        <Icon src={accountCircleIcon} size={18} />
        Log in
      </button>
    );
  }
  return (
    <div className="d-flex align-items-center gap-2">
      <span className="navbar-text text-truncate">{session.user.display_name}</span>
      <button
        type="button"
        className="btn btn-outline-light btn-sm d-flex align-items-center gap-1"
        disabled={logout.isPending}
        onClick={() => logout.mutate()}
      >
        <Icon src={logoutIcon} size={18} />
        Log out
      </button>
    </div>
  );
}
