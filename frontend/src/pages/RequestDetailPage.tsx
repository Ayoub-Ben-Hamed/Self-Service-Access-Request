import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { AccessRequest, User } from "../api/types";
import { useMe } from "../auth/session";
import { DecisionPanel } from "../components/DecisionPanel";
import { Icon } from "../components/Icon";
import { LifecycleStepper } from "../components/Stepper";
import { Timeline } from "../components/Timeline";
import { useToast } from "../components/Toast";
import {
  Avatar,
  Callout,
  ErrorNotice,
  LoadingBlock,
  PageHeader,
  RefreshButton,
  ResourceIcon,
  StatusBadge,
  TypeLabel,
} from "../components/ui";
import { formatDate, timeAgo } from "../lib/format";
import { useAsync } from "../lib/useAsync";

export function RequestDetailPage() {
  const id = Number(useParams().requestId);
  const me = useMe();
  const state = useAsync(() => Promise.all([api.getRequest(id), api.audit(id)]), [id, me.id]);
  const [followUp, setFollowUp] = useState(0);
  const { reload } = state;

  // After approve or retry, look once more a moment later: provisioning usually finishes
  // within a second or two. This is a single follow-up, not polling; Refresh does the rest.
  useEffect(() => {
    if (!followUp) return;
    const timer = window.setTimeout(reload, 2000);
    return () => window.clearTimeout(timer);
  }, [followUp, reload]);

  const back = (
    <Link to={me.is_approver ? "/inbox" : "/requests"} className="back-link">
      <Icon name="arrowLeft" size={16} />
      {me.is_approver ? "Approvals" : "My requests"}
    </Link>
  );

  if (state.loading && !state.data) return <LoadingBlock what="the request" />;
  if (state.error) {
    return (
      <>
        <PageHeader title="Request" back={back} />
        <ErrorNotice error={state.error} onRetry={state.reload} />
      </>
    );
  }
  if (!state.data) return null;
  const [request, events] = state.data;
  const changed = () => {
    reload();
    setFollowUp((n) => n + 1);
  };

  return (
    <>
      <PageHeader
        back={back}
        title={
          <span className="detail-title">
            <ResourceIcon type={request.resource.type} size="lg" />
            <span>
              {request.resource.name}
              <span className="detail-title__meta">
                Request #{request.id} · <TypeLabel type={request.resource.type} />
              </span>
            </span>
          </span>
        }
        actions={
          <>
            <StatusBadge status={request.status} size="lg" />
            <RefreshButton onClick={state.reload} busy={state.loading} />
          </>
        }
      />

      <section className="card card--flush">
        <LifecycleStepper request={request} />
      </section>

      <div className="detail-grid">
        <div className="stack">
          {request.failure_reason && (
            <Callout tone="danger" icon="alert" title="Why provisioning failed">
              <p className="break">{request.failure_reason}</p>
            </Callout>
          )}

          <Actions request={request} me={me} onChanged={changed} onStale={reload} />

          <section className="card" aria-labelledby="details-title">
            <div className="card__head">
              <h2 id="details-title">Details</h2>
            </div>
            <h3 className="label">Justification</h3>
            <blockquote className="quote">{request.justification}</blockquote>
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
                    {request.approver.display_name}
                  </span>
                ) : (
                  "None"
                )}
              </Fact>
              <Fact label="Requested">
                <span title={formatDate(request.requested_at)}>{timeAgo(request.requested_at)}</span>
              </Fact>
              {request.decided_at && (
                <Fact label="Decided">
                  <span title={formatDate(request.decided_at)}>{timeAgo(request.decided_at)}</span>
                </Fact>
              )}
              {request.provisioned_at && (
                <Fact label="Granted in Okta">
                  <span title={formatDate(request.provisioned_at)}>{timeAgo(request.provisioned_at)}</span>
                </Fact>
              )}
              {request.provisioning_attempts > 0 && (
                <Fact label="Okta calls">{request.provisioning_attempts}</Fact>
              )}
            </dl>
          </section>
        </div>

        <section className="card" aria-labelledby="history-title">
          <div className="card__head">
            <h2 id="history-title">Activity</h2>
            <span className="muted small">Audit trail</span>
          </div>
          <Timeline events={events} />
        </section>
      </div>
    </>
  );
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
  onStale,
}: {
  request: AccessRequest;
  me: User;
  onChanged: () => void;
  onStale: () => void;
}) {
  const isRequester = request.requester.id === me.id;
  const isAssigned = request.approver?.id === me.id;
  const approverName = request.approver?.display_name ?? "another approver";

  if (request.status === "pending") {
    if (!me.is_approver) {
      return isRequester ? (
        <Callout tone="info" icon="clock" title={`Waiting for ${approverName}`}>
          You will see the decision here and get notified.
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
    return <DecisionPanel request={request} onDecided={onChanged} onStale={onStale} />;
  }

  if (request.status === "provisioning") {
    return (
      <Callout tone="info" icon="spinner" title="Granting access in Okta">
        This usually takes a few seconds. Use Refresh to see the result.
      </Callout>
    );
  }
  if (request.status === "provisioned") {
    return (
      <Callout tone="success" icon="shield" title="Access is active in Okta">
        {isRequester ? "You can now use it." : `${request.requester.display_name} can now use it.`}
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
    <section className="card card--highlight" aria-labelledby="retry-title">
      <div className="card__head">
        <h2 id="retry-title">Try again</h2>
      </div>
      <p className="small muted">
        Fix the cause first (for example the service admin's role in Okta), then retry. Access that
        already exists counts as success, so retrying is safe.
      </p>
      {error && <ErrorNotice error={error} />}
      <div className="card__actions">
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
