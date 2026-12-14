import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { AccessRequest } from "../api/types";
import { useMe } from "../auth/session";
import { Empty, ErrorNotice, Loading, PageHeader, StatusStamp, TypeTag } from "../components/ui";
import { useAsync } from "../lib/useAsync";

export function CatalogPage() {
  const me = useMe();
  const state = useAsync(
    () => Promise.all([api.resources(), api.listRequests({ requester_id: me.id })]),
    [me.id],
  );
  const [resources, mine] = state.data ?? [[], []];
  const openByResource = new Map<number, AccessRequest>();
  for (const r of mine) {
    if (r.status === "pending" || r.status === "provisioning") openByResource.set(r.resource.id, r);
  }

  return (
    <>
      <PageHeader
        kicker="Catalog"
        title="What do you need access to?"
        actions={<span className="muted">Only listed resources can be requested.</span>}
      />
      {state.loading && !state.data && <Loading what="the catalog" />}
      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}
      {state.data && resources.length === 0 && (
        <Empty title="Nothing is requestable yet.">
          An operator adds apps and groups to the catalog. Run the seed script to get demo entries.
        </Empty>
      )}
      <ul className="catalog">
        {resources.map((resource) => {
          const open = openByResource.get(resource.id);
          return (
            <li key={resource.id} className="card">
              <div className="card__head">
                <TypeTag type={resource.type} />
                <code className="okta-id" title="Okta id">
                  {resource.okta_id}
                </code>
              </div>
              <h2 className="card__title">{resource.name}</h2>
              <p className="card__body">{resource.description || "No description."}</p>
              <div className="card__foot">
                {open ? (
                  <Link to={`/requests/${open.id}`} className="open-request">
                    <span className="open-request__text">You have request #{open.id}</span>{" "}
                    <StatusStamp status={open.status} />
                  </Link>
                ) : (
                  <span className="muted">No open request</span>
                )}
                <Link
                  to={`/catalog/${resource.id}/request`}
                  className="button"
                  aria-label={`Request access to ${resource.name}`}
                >
                  Request access
                </Link>
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}
