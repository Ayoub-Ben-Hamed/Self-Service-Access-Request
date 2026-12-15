import { api } from "../api/client";
import { setCurrentUserId } from "../auth/identity";
import { Icon } from "../components/Icon";
import { Wordmark } from "../components/Layout";
import { LineMap } from "../components/RouteLine";
import { Avatar, ErrorNotice, Skeleton } from "../components/ui";
import { useAsync } from "../lib/useAsync";

/** Shown until a demo identity is chosen (or when the chosen one no longer exists). */
export function ChooseUserPage({ problem }: { problem?: string }) {
  const users = useAsync(() => api.users(), []);
  const health = useAsync(() => api.health(), []);
  const employee = users.data?.find((u) => !u.is_approver);
  const approver = users.data?.find((u) => u.is_approver);
  const real = health.data?.okta === "real";

  return (
    <main id="main" className="welcome">
      <section className="welcome__intro" aria-labelledby="welcome-title">
        <Wordmark size="lg" />
        <h1 id="welcome-title" className="welcome__title">
          Access to Okta apps and groups, requested, approved and provisioned on one line.
        </h1>
        <p className="welcome__lede">
          An employee asks with a reason, a second person decides, and the backend calls the Okta
          API. Every step lands in an audit trail.
        </p>
        <a href="#pick-title" className="btn welcome__jump">
          Choose who you are
          <Icon name="arrowRight" size={16} className="welcome__jump-icon" />
        </a>
        <LineMap tone="dark" />
        {health.data && (
          <p className={`welcome__mode${real ? " welcome__mode--real" : ""}`}>
            <span className="okta-mode__dot" aria-hidden="true" />
            {real
              ? "Connected to a live Okta org: approvals change real access."
              : "Okta is simulated here: nothing is written to an Okta org."}
          </p>
        )}
      </section>

      <section className="welcome__pick" aria-labelledby="pick-title">
        <h2 id="pick-title" className="welcome__pick-title">
          Who are you today?
        </h2>
        <p className="welcome__pick-lede">
          This demo has no sign-in. Pick a person to act as; you can switch at any time from the
          sidebar.
        </p>
        {problem && (
          <p className="welcome__problem" role="alert">
            {problem}
          </p>
        )}
        {users.error && <ErrorNotice error={users.error} onRetry={users.reload} />}
        {users.loading && !users.data && <Skeleton rows={4} />}
        <ul className="personas">
          {users.data?.map((u) => (
            <li key={u.id}>
              <button type="button" className="persona" onClick={() => setCurrentUserId(u.id)}>
                <Avatar name={u.display_name} size="lg" />
                <span className="persona__text">
                  <span className="persona__name">{u.display_name}</span>
                  <span className="persona__email">{u.email}</span>
                </span>
                <span className={`tag ${u.is_approver ? "tag--warning" : "tag--neutral"}`}>
                  {u.is_approver ? "Approver" : "Employee"}
                </span>
                <Icon name="arrowRight" size={18} className="persona__arrow" />
              </button>
            </li>
          ))}
        </ul>

        {employee && approver && (
          <div className="demo-path">
            <h3 className="label">A three-minute tour</h3>
            <ol>
              <li>
                As <strong>{employee.display_name}</strong>, request an app or group and give a reason.
              </li>
              <li>
                Switch to <strong>{approver.display_name}</strong> and approve it from the Approvals queue.
              </li>
              <li>Open the request: the line reaches Okta, then Granted, and the timetable shows each call.</li>
            </ol>
          </div>
        )}
        <p className="welcome__note">
          In production, people sign in with Okta and approver rights come from an Okta group.
        </p>
      </section>
    </main>
  );
}
