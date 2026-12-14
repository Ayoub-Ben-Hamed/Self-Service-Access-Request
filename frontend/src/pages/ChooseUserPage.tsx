import { api } from "../api/client";
import { setCurrentUserId } from "../auth/identity";
import { DemoBanner } from "../components/Layout";
import { ErrorNotice, Loading } from "../components/ui";
import { useAsync } from "../lib/useAsync";

/** Shown when no demo identity is chosen yet (or the chosen one no longer exists). */
export function ChooseUserPage({ problem }: { problem?: string }) {
  const users = useAsync(() => api.users(), []);
  return (
    <div className="shell">
      <DemoBanner />
      <main id="main" className="page page--narrow">
        <p className="kicker">Access Ledger</p>
        <h1>Who are you?</h1>
        <p className="lede">
          This demo has no login. Pick a person to act as. Employees request access; the approver
          reviews requests in their inbox. You can switch at any time from the header.
        </p>
        {problem && <p className="notice notice--warn">{problem}</p>}
        {users.loading && <Loading what="people" />}
        {users.error && <ErrorNotice error={users.error} onRetry={users.reload} />}
        <ul className="people">
          {users.data?.map((u) => (
            <li key={u.id}>
              <button type="button" className="person" onClick={() => setCurrentUserId(u.id)}>
                <span className="person__name">{u.display_name}</span>
                <span className="person__meta">{u.email}</span>
                <span className="person__role">{u.is_approver ? "Approver" : "Employee"}</span>
              </button>
            </li>
          ))}
        </ul>
      </main>
    </div>
  );
}
