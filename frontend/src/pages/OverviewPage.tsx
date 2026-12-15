import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { AccessRequest } from "../api/types";
import { useMe } from "../auth/session";
import { Icon, type IconName } from "../components/Icon";
import { RequestTable } from "../components/RequestList";
import { Avatar, EmptyState, ErrorNotice, LoadingBlock, PageHeader } from "../components/ui";
import { OPEN_STATUSES, timeAgo, type Tone } from "../lib/format";
import { useAsync } from "../lib/useAsync";

function greeting(): string {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

export function OverviewPage() {
  const me = useMe();
  const state = useAsync(
    () =>
      Promise.all([
        api.listRequests({ requester_id: me.id }),
        me.is_approver
          ? api.listRequests({ approver_id: me.id, status: "pending" })
          : Promise.resolve([] as AccessRequest[]),
      ]),
    [me.id, me.is_approver],
  );
  const firstName = me.display_name.split(" ")[0];

  return (
    <>
      <PageHeader
        title={`${greeting()}, ${firstName}`}
        description="Your access at a glance. Request what you need; the approver reviews it and Okta is updated automatically."
        actions={
          <Link to="/catalog" className="btn btn--primary">
            <Icon name="plus" size={16} />
            Request access
          </Link>
        }
      />
      {state.loading && !state.data && <LoadingBlock what="your overview" />}
      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}
      {state.data && <OverviewBody mine={state.data[0]} waiting={state.data[1]} approver={me.is_approver} />}
    </>
  );
}

function OverviewBody({
  mine,
  waiting,
  approver,
}: {
  mine: AccessRequest[];
  waiting: AccessRequest[];
  approver: boolean;
}) {
  const open = mine.filter((r) => OPEN_STATUSES.includes(r.status)).length;
  const granted = mine.filter((r) => r.status === "provisioned").length;
  const failed = mine.filter((r) => r.status === "failed").length;

  return (
    <>
      <section className="stats" aria-label="Summary">
        {approver && <Stat icon="inbox" tone="accent" label="Waiting for your review" value={waiting.length} to="/inbox" />}
        <Stat icon="clock" tone="warning" label="Open requests" value={open} to="/requests" />
        <Stat icon="shield" tone="success" label="Access granted" value={granted} to="/requests" />
        <Stat icon="alert" tone="danger" label="Needs attention" value={failed} to="/requests" />
      </section>

      {approver && (
        <section className="section">
          <div className="section__head">
            <h2>Waiting for your review</h2>
            {waiting.length > 0 && (
              <Link to="/inbox" className="link">
                Open approvals <Icon name="chevronRight" size={14} />
              </Link>
            )}
          </div>
          {waiting.length === 0 ? (
            <EmptyState icon="check" title="You're all caught up">
              New requests assigned to you will show up here.
            </EmptyState>
          ) : (
            <ul className="review-list">
              {waiting.slice(0, 4).map((r) => (
                <li key={r.id}>
                  <Link to={`/requests/${r.id}`} className="review-item">
                    <Avatar name={r.requester.display_name} />
                    <span className="review-item__text">
                      <strong>{r.requester.display_name}</strong> wants{" "}
                      <strong>{r.resource.name}</strong>
                      <span className="review-item__quote">"{r.justification}"</span>
                    </span>
                    <span className="review-item__age">{timeAgo(r.requested_at)}</span>
                    <Icon name="chevronRight" size={16} className="muted" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="section">
        <div className="section__head">
          <h2>Your recent requests</h2>
          {mine.length > 0 && (
            <Link to="/requests" className="link">
              View all <Icon name="chevronRight" size={14} />
            </Link>
          )}
        </div>
        {mine.length === 0 ? (
          <EmptyState
            icon="requests"
            title="No requests yet"
            action={
              <Link to="/catalog" className="btn btn--primary">
                Browse the catalog
              </Link>
            }
          >
            Ask for an app or a group in a few seconds. You will see every step here.
          </EmptyState>
        ) : (
          <RequestTable requests={mine.slice(0, 5)} perspective="requester" />
        )}
      </section>

      <section className="section how">
        <h2 className="visually-hidden">How it works</h2>
        <HowStep n={1} icon="send" title="Request" text="Pick an app or group and say why you need it." />
        <HowStep n={2} icon="user" title="Review" text="Your approver approves or denies. Nobody approves their own request." />
        <HowStep n={3} icon="shield" title="Provision" text="On approval, Okta is updated automatically and you are notified." />
      </section>
    </>
  );
}

function Stat({ icon, tone, label, value, to }: { icon: IconName; tone: Tone; label: string; value: number; to: string }) {
  return (
    <Link to={to} className="stat">
      <span className={`stat__icon tone--${tone}`}>
        <Icon name={icon} size={18} />
      </span>
      <span className="stat__value">{value}</span>
      <span className="stat__label">{label}</span>
    </Link>
  );
}

function HowStep({ n, icon, title, text }: { n: number; icon: IconName; title: string; text: string }) {
  return (
    <div className="how__step">
      <span className="how__icon">
        <Icon name={icon} size={18} />
      </span>
      <p className="how__title">
        <span className="how__n">{n}</span> {title}
      </p>
      <p className="how__text">{text}</p>
    </div>
  );
}

