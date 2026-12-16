import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { AccessRequest, User } from "../api/types";
import { useMe } from "../auth/session";
import { DecisionPanel } from "../components/DecisionPanel";
import { Icon } from "../components/Icon";
import { RouteLine } from "../components/RouteLine";
import { Timetable } from "../components/Timetable";
import { useToast } from "../components/Toast";
import {
  Avatar,
  Callout,
  ErrorNotice,
  LoadingBlock,
  PageHeader,
  plural,
  RefreshButton,
  RouteBullet,
  StatusPlate,
  TypeLabel,
} from "../components/ui";
import { announceChange } from "../lib/events";
import { formatDate } from "../lib/format";
import { FROM_APPROVALS, originOf } from "../lib/nav";
import { whereNow } from "../lib/route";
import { useAsync } from "../lib/useAsync";

/** While Okta is being called, look again every POLL_MS, at most POLL_LIMIT times. */
const POLL_MS = 1500;
const POLL_LIMIT = 40;

export function RequestDetailPage() {
  const id = Number(useParams().requestId);
  const me = useMe();
  const state = useAsync(() => Promise.all([api.getRequest(id), api.audit(id)]), [id, me.id]);
  const { reload } = state;
  const status = state.data?.[0].status;
  const polls = useRef(0);
  const [pollsExhausted, setPollsExhausted] = useState(false);

  // Follow provisioning live: it usually ends within seconds. Stops on its own.
  useEffect(() => {
    if (status !== "provisioning") {
      polls.current = 0;
      setPollsExhausted(false);
      return;
    }
    if (polls.current >= POLL_LIMIT) {
      setPollsExhausted(true);
      return;
    }
    const timer = window.setTimeout(() => {
      polls.current += 1;
      reload();
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [status, state.data, reload]);

  // Tell the shell when the outcome changes, so counts elsewhere stay right.
  const lastStatus = useRef(status);
  useEffect(() => {
    if (lastStatus.current && status && lastStatus.current !== status) announceChange();
    lastStatus.current = status;
  }, [status]);

  // Opened by URL with no origin: an approver looking at someone else's request is
  // "in" Approvals. Record that once, so the sidebar and back link agree.
  const location = useLocation();
  const navigate = useNavigate();
  const origin = originOf(location);
  const request0 = state.data?.[0];
  useEffect(() => {
    if (origin || !request0) return;
    if (request0.requester.id !== me.id && request0.approver?.id === me.id) {
      navigate(location.pathname, { replace: true, state: FROM_APPROVALS });
    }
  }, [origin, request0, me.id, navigate, location.pathname]);

  const toApprovals = origin === "approvals";
  const back = (
    <Link to={toApprovals ? "/inbox" : "/requests"} className="back-link">
      <Icon name="arrowLeft" size={16} />
      {toApprovals ? "Approvals" : "My requests"}
    </Link>
  );

  if (state.loading && !state.data) return <LoadingBlock what="the request" rows={4} />;
  if (state.error && !state.data) {
    return (
      <>
        <PageHeader title="Request" back={back} />
        <ErrorNotice error={state.error} onRetry={state.reload} />
      </>
    );
  }
  if (!state.data) return null;
  const [request, events] = state.data;
  const live = request.status === "provisioning" && !pollsExhausted;
  // The approver reads the justification inside the decision panel instead.
  const deciding =
    request.status === "pending" && me.is_approver && request.approver?.id === me.id && request.requester.id !== me.id;

  return (
    <>
      <PageHeader
        back={back}
        lead={<RouteBullet type={request.resource.type} name={request.resource.name} size="xl" />}
        title={request.resource.name}
        description={
          <span className="detail-meta">
            <span>
              Request <span className="num">#{request.id}</span>
            </span>
            <TypeLabel type={request.resource.type} />
            <span>
              by <strong>{request.requester.display_name}</strong>
            </span>
          </span>
        }
        actions={
          <>
            <StatusPlate status={request.status} size="lg" />
            <RefreshButton onClick={state.reload} busy={state.loading && !live} />
          </>
        }
      />

      <section className="panel panel--route" aria-labelledby="route-title">
        <div className="panel__head">
          <h2 id="route-title">{capitalize(whereNow(request, me.id))}</h2>
          {live && (
            <span className="live" role="status">
              <span className="live__dot" aria-hidden="true" />
              Following live
            </span>
          )}
        </div>
        <RouteLine request={request} />
      </section>

      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}

      <div className="detail-grid">
        <div className="stack">
          {request.failure_reason && (
            <Callout tone="danger" icon="alert" title="Why Okta refused">
              <p className="break">{request.failure_reason}</p>
            </Callout>
          )}

          <Actions request={request} me={me} onChanged={reload} live={live} />

          <section className="panel" aria-labelledby="details-title">
            <div className="panel__head">
              <h2 id="details-title">Details</h2>
            </div>
            {!deciding && (
              <>
                <h3 className="label">Justification from {request.requester.display_name}</h3>
                <blockquote className="quote">{request.justification}</blockquote>
              </>
            )}
            {request.decision_note && (
              <>
                <h3 className="label">Note from {request.approver?.display_name ?? "the approver"}</h3>
                <blockquote className="quote quote--note">{request.decision_note}</blockquote>
              </>
            )}
            <dl className="facts">
              <Fact label="Requester">
                <span className="cell-person">
                  <Avatar name={request.requester.display_name} size="sm" />
                  <span>
                    {request.requester.display_name}
                    <span className="facts__sub">{request.requester.email}</span>
                  </span>
                </span>
              </Fact>
              <Fact label="Approver">
                {request.approver ? (
                  <span className="cell-person">
                    <Avatar name={request.approver.display_name} size="sm" />
                    <span>
                      {request.approver.display_name}
                      <span className="facts__sub">{request.approver.email}</span>
                    </span>
                  </span>
                ) : (
                  "None"
                )}
              </Fact>
              <Fact label="Requested">
                <time dateTime={request.requested_at}>{formatDate(request.requested_at)}</time>
              </Fact>
              {request.decided_at && (
                <Fact label="Decided">
                  <time dateTime={request.decided_at}>{formatDate(request.decided_at)}</time>
                </Fact>
              )}
              {request.provisioned_at && (
                <Fact label="Granted in Okta">
                  <time dateTime={request.provisioned_at}>{formatDate(request.provisioned_at)}</time>
                </Fact>
              )}
              {request.provisioning_attempts > 0 && (
                <Fact label="Provisioning attempts">
                  <span className="num">{request.provisioning_attempts}</span>
                </Fact>
              )}
            </dl>
          </section>
        </div>

        <section className="panel" aria-labelledby="history-title">
          <div className="panel__head">
            <h2 id="history-title">Timetable</h2>
            <span className="muted small">Audit trail, {plural(events.length, "event")}</span>
          </div>
          <Timetable events={events} />
        </section>
      </div>
    </>
  );
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="facts__item">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** What the current user may do with this request, and why not when they may not. */
function Actions({
  request,
  me,
  onChanged,
  live,
}: {
  request: AccessRequest;
  me: User;
  onChanged: () => void;
  live: boolean;
}) {
  const isRequester = request.requester.id === me.id;
  const isAssigned = request.approver?.id === me.id;
  const approverName = request.approver?.display_name ?? "another approver";

  if (request.status === "pending") {
    if (!me.is_approver) {
      return isRequester ? (
        <Callout tone="warning" icon="clock" title="Nothing to do for now">
          {approverName} decides next. The decision shows up on this page and you get a notification.
        </Callout>
      ) : null;
    }
    if (isRequester) {
      return (
        <Callout tone="info" icon="shield" title="You cannot decide on your own request">
          Separation of duties: it is assigned to {approverName}.
        </Callout>
      );
    }
    if (!isAssigned) {
      return (
        <Callout tone="info" icon="user" title={`Assigned to ${approverName}`}>
          Only the assigned approver can decide.
        </Callout>
      );
    }
    return <DecisionPanel request={request} onDecided={onChanged} onStale={onChanged} />;
  }

  if (request.status === "provisioning") {
    return (
      <Callout tone="info" icon="spinner" title="Granting access in Okta">
        {live
          ? "This page updates by itself as soon as Okta answers."
          : "This is taking longer than usual. Use Refresh to check again."}
      </Callout>
    );
  }
  if (request.status === "provisioned") {
    return (
      <Callout tone="success" icon="shield" title="Access is active in Okta">
        {isRequester ? "You can use it now." : `${request.requester.display_name} can use it now.`}
      </Callout>
    );
  }
  if (request.status === "failed" && me.is_approver && isAssigned && !isRequester) {
    return <RetryPanel request={request} onRetried={onChanged} />;
  }
  if (request.status === "failed") {
    return (
      <Callout tone="danger" icon="alert" title="Provisioning failed">
        {approverName} has been told and can retry once the cause is fixed.
      </Callout>
    );
  }
  return null;
}

function RetryPanel({ request, onRetried }: { request: AccessRequest; onRetried: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <section className="panel panel--decision" aria-labelledby="retry-title">
      <div className="panel__head">
        <h2 id="retry-title">Retry provisioning</h2>
        <span className="tag tag--warning">Assigned to you</span>
      </div>
      <p className="panel__lede">
        Fix the cause first, for example the service admin's role in Okta. Access that already exists
        counts as success, so retrying is safe. The timetable shows each failed call.
      </p>
      {error && <ErrorNotice error={error} />}
      <div className="panel__actions">
        <button
          type="button"
          className="btn btn--primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              await api.retry(request.id);
              toast({ tone: "info", title: "Retry started", body: "Okta is being called again." });
              announceChange();
              onRetried();
            } catch (err) {
              setError(err as ApiError);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Icon name="refresh" size={16} className={busy ? "spin" : undefined} />
          Retry provisioning
        </button>
      </div>
    </section>
  );
}
