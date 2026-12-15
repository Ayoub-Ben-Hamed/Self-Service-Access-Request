import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { RequestStatus } from "../api/types";
import { useMe } from "../auth/session";
import { Icon } from "../components/Icon";
import { RequestTable } from "../components/RequestList";
import { EmptyState, ErrorNotice, LoadingBlock, PageHeader, RefreshButton } from "../components/ui";
import { STATUS_META } from "../lib/format";
import { useAsync } from "../lib/useAsync";

const FILTERS: (RequestStatus | "all")[] = ["all", "pending", "provisioning", "provisioned", "failed", "denied"];

export function MyRequestsPage() {
  const me = useMe();
  const [filter, setFilter] = useState<RequestStatus | "all">("all");
  const [query, setQuery] = useState("");
  const requests = useAsync(() => api.listRequests({ requester_id: me.id }), [me.id]);
  const all = requests.data ?? [];
  const count = (f: RequestStatus | "all") => (f === "all" ? all.length : all.filter((r) => r.status === f).length);
  const shown = all.filter(
    (r) =>
      (filter === "all" || r.status === filter) &&
      r.resource.name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <>
      <PageHeader
        title="My requests"
        description="Everything you asked for and where it is on its route. Open one for its full timetable."
        actions={
          <>
            <RefreshButton onClick={requests.reload} busy={requests.loading} />
            <Link to="/catalog" className="btn btn--primary">
              <Icon name="plus" size={16} />
              New request
            </Link>
          </>
        }
      />

      {requests.data && all.length > 0 && (
        <div className="toolbar">
          <div className="chips" role="group" aria-label="Filter by status">
            {FILTERS.filter((f) => f === "all" || count(f) > 0).map((f) => (
              <button key={f} type="button" className="chip" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {f === "all" ? "All" : STATUS_META[f].label}
                <span className="chip__count">{count(f)}</span>
              </button>
            ))}
          </div>
          <label className="search search--compact">
            <Icon name="search" size={16} />
            <span className="visually-hidden">Search by resource</span>
            <input type="search" placeholder="Search by app or group" value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
        </div>
      )}

      {requests.loading && !requests.data && <LoadingBlock what="your requests" />}
      {requests.error && <ErrorNotice error={requests.error} onRetry={requests.reload} />}
      {requests.data && all.length === 0 && (
        <EmptyState
          icon="send"
          title="You have not requested anything yet"
          action={
            <Link to="/catalog" className="btn btn--primary">
              Browse the catalog
            </Link>
          }
        >
          Ask for an app or a group; you follow every station of it here.
        </EmptyState>
      )}
      {all.length > 0 && shown.length === 0 && (
        <EmptyState
          icon="search"
          title="No request matches"
          action={
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => {
                setFilter("all");
                setQuery("");
              }}
            >
              Show all requests
            </button>
          }
        />
      )}
      {shown.length > 0 && <RequestTable requests={shown} perspective="requester" />}
    </>
  );
}
