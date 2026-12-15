import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "../api/client";
import type { AccessRequest, ResourceType } from "../api/types";
import { useMe } from "../auth/session";
import { Icon } from "../components/Icon";
import { RequestDrawer } from "../components/RequestDrawer";
import { Callout, EmptyState, ErrorNotice, LoadingBlock, PageHeader, ResourceIcon, StatusBadge, TypeLabel } from "../components/ui";
import { OPEN_STATUSES } from "../lib/format";
import { useAsync } from "../lib/useAsync";

type Filter = "all" | ResourceType;

export function CatalogPage() {
  const me = useMe();
  const navigate = useNavigate();
  const { resourceId } = useParams();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const state = useAsync(
    () => Promise.all([api.resources(), api.listRequests({ requester_id: me.id })]),
    [me.id],
  );
  const [resources, mine] = state.data ?? [[], []];

  // The newest request per resource tells the card what to show.
  const latest = useMemo(() => {
    const map = new Map<number, AccessRequest>();
    for (const r of mine) if (!map.has(r.resource.id)) map.set(r.resource.id, r);
    return map;
  }, [mine]);

  const shown = resources.filter(
    (r) =>
      (filter === "all" || r.type === filter) &&
      (r.name + " " + r.description).toLowerCase().includes(query.trim().toLowerCase()),
  );
  const selected = resources.find((r) => String(r.id) === resourceId);
  const close = useCallback(() => navigate("/catalog"), [navigate]);

  return (
    <>
      <PageHeader
        title="Request access"
        description="Apps and groups you can ask for. Only what is listed here can be requested."
      />

      <div className="toolbar">
        <label className="search">
          <Icon name="search" size={16} />
          <span className="visually-hidden">Search the catalog</span>
          <input
            type="search"
            placeholder="Search apps and groups"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <div className="segmented" role="group" aria-label="Filter by type">
          {(["all", "app", "group"] as Filter[]).map((f) => (
            <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {f === "all" ? "All" : f === "app" ? "Apps" : "Groups"}
            </button>
          ))}
        </div>
      </div>

      {state.loading && !state.data && <LoadingBlock what="the catalog" />}
      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}
      {state.data && shown.length === 0 && (
        <EmptyState icon="search" title={resources.length ? "No match" : "Nothing is requestable yet"}>
          {resources.length
            ? "Try another word or filter."
            : "An operator adds apps and groups to the catalog. Run the seed script for demo entries."}
        </EmptyState>
      )}

      <ul className="catalog">
        {shown.map((resource) => {
          const last = latest.get(resource.id);
          const open = last && OPEN_STATUSES.includes(last.status) ? last : undefined;
          const granted = last?.status === "provisioned" ? last : undefined;
          return (
            <li key={resource.id} className="resource-card">
              <div className="resource-card__top">
                <ResourceIcon type={resource.type} size="lg" />
                {granted && (
                  <span className="resource-card__flag">
                    <Icon name="check" size={13} /> You have access
                  </span>
                )}
              </div>
              <h2 className="resource-card__name">{resource.name}</h2>
              <TypeLabel type={resource.type} />
              <p className="resource-card__description">{resource.description || "No description."}</p>
              <div className="resource-card__foot">
                {last ? (
                  <Link to={`/requests/${last.id}`} className="resource-card__open">
                    <StatusBadge status={last.status} />
                    <span>{open ? "View request" : "Last request"} #{last.id}</span>
                  </Link>
                ) : (
                  <span className="muted small">Not requested yet</span>
                )}
                <Link
                  to={`/catalog/${resource.id}/request`}
                  className={`btn ${open || granted ? "btn--secondary" : "btn--primary"}`}
                  aria-label={`Request access to ${resource.name}`}
                >
                  {open || granted ? "Request again" : "Request"}
                </Link>
              </div>
            </li>
          );
        })}
      </ul>

      {selected && <RequestDrawer resource={selected} onClose={close} />}
      {resourceId && state.data && !selected && (
        <Callout tone="warning" icon="info" title="This resource is not in the catalog">
          It may have been retired. Pick another one above.
        </Callout>
      )}
    </>
  );
}
