import { useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { AccessRequest } from "../api/types";
import { useMe } from "../auth/session";
import { Icon } from "../components/Icon";
import { RequestTable } from "../components/RequestList";
import { useToast } from "../components/Toast";
import {
  Avatar,
  EmptyState,
  ErrorNotice,
  LoadingBlock,
  PageHeader,
  RefreshButton,
  ResourceIcon,
  TypeLabel,
} from "../components/ui";
import { formatDate, timeAgo } from "../lib/format";
import { useAsync } from "../lib/useAsync";

type Tab = "waiting" | "decided";

export function InboxPage() {
  const me = useMe();
  const [tab, setTab] = useState<Tab>("waiting");
  const assigned = useAsync(() => api.listRequests({ approver_id: me.id }), [me.id]);

  if (!me.is_approver) {
    return (
      <EmptyState icon="inbox" title="Only approvers have an inbox">
        Switch to an approver with the identity switcher.
      </EmptyState>
    );
  }

  const all = assigned.data ?? [];
  const waiting = all.filter((r) => r.status === "pending");
  const decided = all.filter((r) => r.status !== "pending");

  return (
    <>
      <PageHeader
        title="Approvals"
        description="Requests assigned to you. You can approve directly; denying asks for a note, so it opens the request."
        actions={<RefreshButton onClick={assigned.reload} busy={assigned.loading} />}
      />
      <div className="tabs" role="tablist" aria-label="Approvals">
        <TabButton active={tab === "waiting"} onClick={() => setTab("waiting")} count={waiting.length}>
          Waiting for you
        </TabButton>
        <TabButton active={tab === "decided"} onClick={() => setTab("decided")} count={decided.length}>
          Decided
        </TabButton>
      </div>

      <div role="tabpanel">
        {assigned.loading && !assigned.data && <LoadingBlock what="your approvals" />}
        {assigned.error && <ErrorNotice error={assigned.error} onRetry={assigned.reload} />}
        {assigned.data && tab === "waiting" && waiting.length === 0 && (
          <EmptyState icon="check" title="You're all caught up">
            New requests assigned to you will show up here.
          </EmptyState>
        )}
        {assigned.data && tab === "decided" && decided.length === 0 && (
          <EmptyState icon="history" title="No decisions yet" />
        )}
        {tab === "waiting" && waiting.length > 0 && (
          <ul className="review-cards">
            {waiting.map((r) => (
              <ReviewCard key={r.id} request={r} onDecided={assigned.reload} />
            ))}
          </ul>
        )}
        {tab === "decided" && decided.length > 0 && <RequestTable requests={decided} perspective="approver" />}
      </div>
    </>
  );
}

function ReviewCard({ request, onDecided }: { request: AccessRequest; onDecided: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function approve() {
    setBusy(true);
    setError(null);
    try {
      await api.decide(request.id, { decision: "approve" });
      toast({
        tone: "success",
        title: `Approved #${request.id}`,
        body: `${request.resource.name} is being granted to ${request.requester.display_name}.`,
      });
      onDecided();
    } catch (err) {
      setError(err as ApiError);
      setBusy(false);
    }
  }

  return (
    <li className="review-card">
      <div className="review-card__head">
        <Avatar name={request.requester.display_name} />
        <div className="review-card__who">
          <strong>{request.requester.display_name}</strong>
          <span className="muted">{request.requester.email}</span>
        </div>
        <time className="review-card__age" dateTime={request.requested_at} title={formatDate(request.requested_at)}>
          {timeAgo(request.requested_at)}
        </time>
      </div>
      <div className="review-card__resource">
        <ResourceIcon type={request.resource.type} size="sm" />
        <span>
          <strong>{request.resource.name}</strong> <TypeLabel type={request.resource.type} />
        </span>
      </div>
      <blockquote className="quote">{request.justification}</blockquote>
      {error && <ErrorNotice error={error} />}
      <div className="review-card__actions">
        <Link to={`/requests/${request.id}`} className="btn btn--secondary">
          Review details
        </Link>
        <button type="button" className="btn btn--success" onClick={approve} disabled={busy}>
          {busy ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="check" size={16} />}
          Approve
        </button>
      </div>
    </li>
  );
}

function TabButton({
  active,
  onClick,
  count,
  children,
}: {
  active: boolean;
  onClick: () => void;
  count: number;
  children: React.ReactNode;
}) {
  return (
    <button type="button" role="tab" aria-selected={active} className="tab" onClick={onClick}>
      {children}
      <span className="tab__count">{count}</span>
    </button>
  );
}
