import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { AccessRequest, User } from "../api/types";
import { useMe } from "../auth/session";
import { DecisionPanel } from "../components/DecisionPanel";
import { Timeline } from "../components/Timeline";
import { ErrorNotice, Loading, PageHeader, RefreshButton, StatusStamp, TypeTag } from "../components/ui";
import { formatDate, STATUS_META } from "../lib/format";
import { useAsync } from "../lib/useAsync";

export function RequestDetailPage() {
  const id = Number(useParams().requestId);
  const me = useMe();
  const location = useLocation();
  const [flash, setFlash] = useState<string | null>(
    (location.state as { flash?: string } | null)?.flash ?? null,
  );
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

  if (state.loading && !state.data) return <Loading what="the request" />;
  if (state.error) {
    return (
      <>
        <ErrorNotice error={state.error} onRetry={state.reload} />
        <p>
          <Link to="/requests">Back to your requests</Link>
        </p>
      </>
    );
  }
  if (!state.data) return null;
  const [request, events] = state.data;

  return (
    <>
      <PageHeader
        kicker={`Request #${request.id}`}
        title={request.resource.name}
        actions={<RefreshButton onClick={state.reload} busy={state.loading} />}
      />
      {flash && (
        <p className="notice notice--ok" role="status">
          {flash}
        </p>
      )}
      <div className="split split--detail">
        <div className="stack">
          <section className="panel" aria-labelledby="status-title">
            <h2 id="status-title" className="visually-hidden">
              Status
            </h2>
            <div className="status-line">
              <StatusStamp status={request.status} large />
              <span className="muted">{STATUS_META[request.status].hint}</span>
            </div>
            <dl className="facts">
              <Fact label="Resource">
                <TypeTag type={request.resource.type} /> {request.resource.name}
              </Fact>
              <Fact label="Requester">
                {request.requester.display_name} <span className="muted">{request.requester.email}</span>
              </Fact>
              <Fact label="Approver">{request.approver?.display_name ?? "none"}</Fact>
              <Fact label="Requested">{formatDate(request.requested_at)}</Fact>
              {request.decided_at && <Fact label="Decided">{formatDate(request.decided_at)}</Fact>}
              {request.provisioned_at && (
                <Fact label="Provisioned">{formatDate(request.provisioned_at)}</Fact>
              )}
              {request.provisioning_attempts > 0 && (
                <Fact label="Okta attempts">{request.provisioning_attempts}</Fact>
              )}
            </dl>
            <h3 className="subhead">Justification</h3>
            <blockquote className="quote">{request.justification}</blockquote>
            {request.decision_note && (
              <>
                <h3 className="subhead">Approver's note</h3>
                <blockquote className="quote quote--note">{request.decision_note}</blockquote>
              </>
            )}
            {request.failure_reason && (
              <div className="notice notice--error">
                <p className="notice__title">Why provisioning failed</p>
                <p>{request.failure_reason}</p>
              </div>
            )}
          </section>
          <Actions
            request={request}
            me={me}
            onChanged={(message) => {
              setFlash(message);
              state.reload();
              setFollowUp((n) => n + 1);
            }}
            onStale={state.reload}
          />
        </div>
        <section className="panel" aria-labelledby="history-title">
          <h2 id="history-title" className="panel__title">
            History
          </h2>
          <Timeline events={events} />
        </section>
      </div>
    </>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="fact">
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
  onChanged: (message: string) => void;
  onStale: () => void;
}) {
  const isRequester = request.requester.id === me.id;
  const isAssigned = request.approver?.id === me.id;

  if (request.status === "pending") {
    if (!me.is_approver) return null;
    if (isRequester) {
      return (
        <p className="notice notice--info">
          You cannot decide on your own request (separation of duties). It is assigned to{" "}
          {request.approver?.display_name ?? "another approver"}.
        </p>
      );
    }
    if (!isAssigned) {
      return (
        <p className="notice notice--info">
          Assigned to {request.approver?.display_name ?? "another approver"}. Only the assigned approver
          can decide.
        </p>
      );
    }
    return <DecisionPanel request={request} onDecided={onChanged} onStale={onStale} />;
  }

  if (request.status === "provisioning") {
    return (
      <p className="notice notice--info">
        Approved. Access is being granted in Okta. Use Refresh to see the outcome.
      </p>
    );
  }

  if (request.status === "failed" && me.is_approver && isAssigned && !isRequester) {
    return <RetryPanel request={request} onRetried={onChanged} />;
  }
  return null;
}

function RetryPanel({ request, onRetried }: { request: AccessRequest; onRetried: (m: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <section className="panel panel--decision" aria-labelledby="retry-title">
      <h2 id="retry-title" className="panel__title">
        Try provisioning again
      </h2>
      <p className="small">
        Fix the cause first (for example the service admin's role in Okta), then retry. Granting access
        that already exists counts as success.
      </p>
      {error && <ErrorNotice error={error} />}
      <div className="form__actions">
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              await api.retry(request.id);
              onRetried("Retry started.");
            } catch (err) {
              setError(err as ApiError);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Retrying..." : "Retry provisioning"}
        </button>
      </div>
    </section>
  );
}
