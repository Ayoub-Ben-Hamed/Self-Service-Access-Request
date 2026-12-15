import { useState, type KeyboardEvent, type ReactNode } from "react";

import { api } from "../api/client";
import { useMe } from "../auth/session";
import { RequestTable } from "../components/RequestList";
import { ReviewItem } from "../components/ReviewItem";
import { EmptyState, ErrorNotice, LoadingBlock, PageHeader, RefreshButton } from "../components/ui";
import { useAsync } from "../lib/useAsync";

type Tab = "waiting" | "decided";

export function InboxPage() {
  const me = useMe();
  const [tab, setTab] = useState<Tab>("waiting");
  const assigned = useAsync(() => api.listRequests({ approver_id: me.id }), [me.id]);

  if (!me.is_approver) {
    return (
      <EmptyState icon="inbox" title="Only approvers have an approvals queue">
        Switch to an approver with the identity switcher in the sidebar.
      </EmptyState>
    );
  }

  const all = assigned.data ?? [];
  const waiting = all.filter((r) => r.status === "pending");
  const decided = all.filter((r) => r.status !== "pending");

  // Arrow keys move between tabs, as the ARIA tabs pattern expects.
  const onTabKey = (e: KeyboardEvent) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const next: Tab = tab === "waiting" ? "decided" : "waiting";
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  };

  return (
    <>
      <PageHeader
        title="Approvals"
        description="Requests assigned to you. Approve in one click; a denial needs a short note for the requester."
        actions={<RefreshButton onClick={assigned.reload} busy={assigned.loading} />}
      />
      <div className="tabs" role="tablist" aria-label="Approvals" onKeyDown={onTabKey}>
        <TabButton id="waiting" active={tab === "waiting"} onClick={() => setTab("waiting")} count={waiting.length}>
          Waiting for you
        </TabButton>
        <TabButton id="decided" active={tab === "decided"} onClick={() => setTab("decided")} count={decided.length}>
          Decided
        </TabButton>
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tabpanel">
        {assigned.loading && !assigned.data && <LoadingBlock what="your approvals" />}
        {assigned.error && <ErrorNotice error={assigned.error} onRetry={assigned.reload} />}
        {assigned.data && tab === "waiting" && waiting.length === 0 && (
          <EmptyState icon="check" title="Nothing is waiting for you">
            New requests assigned to you appear here. Decided ones move to the Decided tab.
          </EmptyState>
        )}
        {assigned.data && tab === "decided" && decided.length === 0 && (
          <EmptyState icon="history" title="No decisions yet">
            Requests you approve or deny are listed here with their outcome in Okta.
          </EmptyState>
        )}
        {tab === "waiting" && waiting.length > 0 && (
          <ul className="queue">
            {waiting.map((r) => (
              <ReviewItem key={r.id} request={r} onDecided={assigned.reload} />
            ))}
          </ul>
        )}
        {tab === "decided" && decided.length > 0 && <RequestTable requests={decided} perspective="approver" />}
      </div>
    </>
  );
}

function TabButton({
  id,
  active,
  onClick,
  count,
  children,
}: {
  id: Tab;
  active: boolean;
  onClick: () => void;
  count: number;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="tab"
      id={`tab-${id}`}
      aria-selected={active}
      aria-controls={`panel-${id}`}
      tabIndex={active ? 0 : -1}
      className="tab"
      onClick={onClick}
    >
      {children}
      <span className="tab__count">{count}</span>
    </button>
  );
}
