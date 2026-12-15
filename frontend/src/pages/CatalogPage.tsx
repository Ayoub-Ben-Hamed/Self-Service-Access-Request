import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "../api/client";
import type { AccessRequest, ResourceType } from "../api/types";
import { useMe } from "../auth/session";
import { Icon } from "../components/Icon";
import { RequestDrawer } from "../components/RequestDrawer";
import { MiniRoute } from "../components/RouteLine";
import { Callout, EmptyState, ErrorNotice, LoadingBlock, PageHeader, RouteBullet, TypeLabel } from "../components/ui";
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

  // The newest request per resource tells the row what to offer.
  const latest = useMemo(() => {
    const map = new Map<number, AccessRequest>();
    for (const r of mine) if (!map.has(r.resource.id)) map.set(r.resource.id, r);
    return map;
  }, [mine]);

  const needle = query.trim().toLowerCase();
  const matches = (type: Filter) =>
    resources.filter(
      (r) => (type === "all" || r.type === type) && (r.name + " " + r.description).toLowerCase().includes(needle),
    );
  const shown = matches(filter);
  const selected = resources.find((r) => String(r.id) === resourceId);
  const close = useCallback(() => navigate("/catalog"), [navigate]);

  return (
    <>
      <PageHeader
        title="Request access"
        description="The apps and groups you can ask for. Only what is listed here can be requested."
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
              <span className="segmented__count">{state.data ? matches(f).length : ""}</span>
            </button>
          ))}
        </div>
      </div>

      {state.loading && !state.data && <LoadingBlock what="the catalog" />}
      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}
      {state.data && shown.length === 0 && (
        <EmptyState
          icon="search"
          title={resources.length ? "Nothing matches" : "Nothing is requestable yet"}
          action={
            resources.length ? (
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => {
                  setQuery("");
                  setFilter("all");
                }}
              >
                Clear search and filter
              </button>
            ) : undefined
          }
        >
          {resources.length
            ? "No app or group has that word in its name or description."
            : "An operator adds apps and groups to the catalog. Run the seed script for demo entries."}
        </EmptyState>
      )}

      {shown.length > 0 && (
        <ul className="catalog">
          {shown.map((resource) => {
            const last = latest.get(resource.id);
            const open = last && OPEN_STATUSES.includes(last.status) ? last : undefined;
            const granted = last?.status === "provisioned" ? last : undefined;
            return (
              <li key={resource.id} className="catalog-row">
                <RouteBullet type={resource.type} name={resource.name} size="lg" />
                <div className="catalog-row__text">
                  <h2 className="catalog-row__name">{resource.name}</h2>
                  <p className="catalog-row__meta">
                    <TypeLabel type={resource.type} />
                    <span aria-hidden="true"> · </span>
                    <code>{resource.okta_id}</code>
                  </p>
                  <p className="catalog-row__description">{resource.description || "No description."}</p>
                </div>
                <div className="catalog-row__state">
                  {last ? (
                    <Link to={`/requests/${last.id}`} className="catalog-row__last">
                      <MiniRoute request={last} />
                      <span className="catalog-row__last-link">
                        {open ? "Open request" : "Last request"} <span className="num">#{last.id}</span>
                      </span>
                    </Link>
                  ) : (
                    <span className="muted small">Not requested yet</span>
                  )}
                </div>
                <div className="catalog-row__action">
                  {open ? (
                    <Link to={`/requests/${open.id}`} className="btn btn--secondary">
                      Follow request
                    </Link>
                  ) : (
                    <Link
                      to={`/catalog/${resource.id}/request`}
                      className={`btn ${granted ? "btn--secondary" : "btn--primary"}`}
                      aria-label={`${granted ? "Request again" : "Request"} ${resource.name}`}
                    >
                      {granted ? "Request again" : "Request"}
                    </Link>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {selected && <RequestDrawer key={selected.id} resource={selected} onClose={close} />}
      {resourceId && state.data && !selected && (
        <Callout tone="warning" icon="info" title="This resource is not in the catalog">
          It may have been retired. Pick another one above.
        </Callout>
      )}
    </>
  );
}
