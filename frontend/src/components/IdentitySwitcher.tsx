import { useId } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api/client";
import { setCurrentUserId, useCurrentUserId } from "../auth/identity";
import { useMe } from "../auth/session";
import { useAsync } from "../lib/useAsync";
import { Icon } from "./Icon";
import { Avatar } from "./ui";

/** Dev-only: pick which local user the UI acts as. Replaced by real sign-in later.
 *  A native select sits over the card, so it stays keyboard and screen reader friendly. */
export function IdentitySwitcher() {
  const id = useId();
  const me = useMe();
  const current = useCurrentUserId();
  const users = useAsync(() => api.users(), []);
  const navigate = useNavigate();

  return (
    <div className="identity">
      <label htmlFor={id} className="identity__label">
        Acting as <span className="identity__demo">demo, no sign-in</span>
      </label>
      <div className="identity__card">
        <Avatar name={me.display_name} />
        <span className="identity__text">
          <span className="identity__name">{me.display_name}</span>
          <span className="identity__role">{me.is_approver ? "Approver" : "Employee"}</span>
        </span>
        <Icon name="chevronsUpDown" size={16} className="identity__chevron" />
        <select
          id={id}
          className="identity__select"
          value={current ?? ""}
          onChange={(e) => {
            setCurrentUserId(e.target.value ? Number(e.target.value) : null);
            navigate("/");
          }}
          disabled={!users.data}
        >
          {!users.data && <option value={current ?? ""}>{me.display_name}</option>}
          {users.data?.map((u) => (
            <option key={u.id} value={u.id}>
              {u.display_name}
              {u.is_approver ? " (approver)" : ""}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
