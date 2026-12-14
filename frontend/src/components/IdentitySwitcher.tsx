import { useId } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api/client";
import { setCurrentUserId, useCurrentUserId } from "../auth/identity";
import { useAsync } from "../lib/useAsync";

/** Dev-only: pick which local user the UI acts as. Replaced by real sign-in later. */
export function IdentitySwitcher() {
  const id = useId();
  const current = useCurrentUserId();
  const users = useAsync(() => api.users(), []);
  const navigate = useNavigate();

  return (
    <div className="switcher">
      <label htmlFor={id} className="switcher__label">
        Acting as <span className="switcher__badge">demo</span>
      </label>
      <select
        id={id}
        value={current ?? ""}
        onChange={(e) => {
          setCurrentUserId(e.target.value ? Number(e.target.value) : null);
          navigate("/");
        }}
        disabled={!users.data}
      >
        {!users.data && <option value={current ?? ""}>Loading users...</option>}
        {users.data?.map((u) => (
          <option key={u.id} value={u.id}>
            {u.display_name}
            {u.is_approver ? " (approver)" : ""}
          </option>
        ))}
      </select>
    </div>
  );
}
