import { api } from "../api/client";
import { setCurrentUserId } from "../auth/identity";
import { Icon } from "../components/Icon";
import { Brand } from "../components/Layout";
import { Avatar, Badge, ErrorNotice, Skeleton } from "../components/ui";
import { useAsync } from "../lib/useAsync";

/** Shown until a demo identity is chosen (or when the chosen one no longer exists). */
export function ChooseUserPage({ problem }: { problem?: string }) {
  const users = useAsync(() => api.users(), []);
  return (
    <main id="main" className="welcome">
      <div className="welcome__panel">
        <Brand />
        <h1 className="welcome__title">Who are you today?</h1>
        <p className="welcome__lede">
          Self-service access to Okta apps and groups, with an approver in the loop and every step
          audited. This demo has no sign-in: pick a person to act as. You can switch at any time.
        </p>
        {problem && <p className="welcome__problem">{problem}</p>}
        {users.error && <ErrorNotice error={users.error} onRetry={users.reload} />}
        {users.loading && <Skeleton card lines={4} />}
        <ul className="personas">
          {users.data?.map((u) => (
            <li key={u.id}>
              <button type="button" className="persona" onClick={() => setCurrentUserId(u.id)}>
                <Avatar name={u.display_name} size="lg" />
                <span className="persona__text">
                  <span className="persona__name">{u.display_name}</span>
                  <span className="persona__email">{u.email}</span>
                </span>
                <Badge tone={u.is_approver ? "accent" : "neutral"}>
                  {u.is_approver ? "Approver" : "Employee"}
                </Badge>
                <Icon name="chevronRight" className="persona__chevron" />
              </button>
            </li>
          ))}
        </ul>
        <p className="welcome__note">
          <Icon name="info" size={14} /> Demo mode. In production, people sign in with Okta and
          approver rights come from an Okta group.
        </p>
      </div>
    </main>
  );
}
