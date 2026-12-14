import { useState } from "react";

import { api } from "../api/client";
import { useMe } from "../auth/session";
import { RequestList } from "../components/RequestList";
import { Empty, ErrorNotice, Loading, PageHeader, RefreshButton } from "../components/ui";
import { useAsync } from "../lib/useAsync";

type Tab = "waiting" | "decided";

export function InboxPage() {
  const me = useMe();
  const [tab, setTab] = useState<Tab>("waiting");
  const assigned = useAsync(() => api.listRequests({ approver_id: me.id }), [me.id]);

  if (!me.is_approver) {
    return <Empty title="Only approvers have an inbox.">Switch to an approver in the header.</Empty>;
  }

  const all = assigned.data ?? [];
  const waiting = all.filter((r) => r.status === "pending");
  const decided = all.filter((r) => r.status !== "pending");
  const shown = tab === "waiting" ? waiting : decided;

  return (
    <>
      <PageHeader
        kicker="Approvals"
        title="Requests assigned to you"
        actions={<RefreshButton onClick={assigned.reload} busy={assigned.loading} />}
      />
      <div className="tabs" role="tablist" aria-label="Inbox">
        <TabButton active={tab === "waiting"} onClick={() => setTab("waiting")}>
          Waiting for you ({waiting.length})
        </TabButton>
        <TabButton active={tab === "decided"} onClick={() => setTab("decided")}>
          Decided ({decided.length})
        </TabButton>
      </div>
      <div role="tabpanel">
        {assigned.loading && !assigned.data && <Loading what="your inbox" />}
        {assigned.error && <ErrorNotice error={assigned.error} onRetry={assigned.reload} />}
        {assigned.data && shown.length === 0 && (
          <Empty title={tab === "waiting" ? "Nothing is waiting for you." : "No decisions yet."}>
            {tab === "waiting" ? "New requests assigned to you appear here." : null}
          </Empty>
        )}
        {shown.length > 0 && <RequestList requests={shown} perspective="approver" />}
      </div>
    </>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      className={`tab${active ? " tab--active" : ""}`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}
