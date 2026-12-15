import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { AccessRequest } from "../api/types";
import { useMe } from "../auth/session";
import { Icon } from "../components/Icon";
import { ReviewItem } from "../components/ReviewItem";
import { LineMap, MiniRoute } from "../components/RouteLine";
import { EmptyState, ErrorNotice, LoadingBlock, PageHeader, plural, RouteBullet, SectionHead, StatusPlate } from "../components/ui";
import { formatDate, OPEN_STATUSES, timeAgo } from "../lib/format";
import { useAsync } from "../lib/useAsync";

export function OverviewPage() {
  const me = useMe();
  const state = useAsync(
    () =>
      Promise.all([
        api.listRequests({ requester_id: me.id }),
        me.is_approver
          ? api.listRequests({ approver_id: me.id, status: "pending" })
          : Promise.resolve([] as AccessRequest[]),
      ]),
    [me.id, me.is_approver],
  );

  return (
    <>
      <PageHeader
        title="Overview"
        description={state.data ? summary(state.data[0], state.data[1], me.is_approver) : " "}
        actions={
          <Link to="/catalog" className="btn btn--primary">
            <Icon name="plus" size={16} />
            Request access
          </Link>
        }
      />
      {state.loading && !state.data && <LoadingBlock what="your overview" />}
      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}
      {state.data && (
        <>
          {me.is_approver && (
            <section className="section" aria-labelledby="queue-title">
              <SectionHead
                id="queue-title"
                title="Waiting for your decision"
                count={state.data[1].length}
                link={state.data[1].length > 3 ? { to: "/inbox", label: "All approvals" } : undefined}
              />
              {state.data[1].length === 0 ? (
                <EmptyState icon="check" title="Nothing is waiting for you" compact>
                  New requests assigned to you appear here, with Approve and Deny on each.
                </EmptyState>
              ) : (
                <ul className="queue">
                  {state.data[1].slice(0, 3).map((r) => (
                    <ReviewItem key={r.id} request={r} onDecided={state.reload} />
                  ))}
                </ul>
              )}
            </section>
          )}

          <section className="section" aria-labelledby="mine-title">
            <SectionHead
              id="mine-title"
              title="Your requests"
              count={state.data[0].length}
              link={state.data[0].length > 0 ? { to: "/requests", label: "All your requests" } : undefined}
            />
            {state.data[0].length === 0 ? (
              <EmptyState
                icon="send"
                title="You have not requested anything yet"
                action={
                  <Link to="/catalog" className="btn btn--primary">
                    Browse the catalog
                  </Link>
                }
              >
                Pick an app or group and say why you need it. You follow it here, station by station.
              </EmptyState>
            ) : (
              <ul className="journeys">
                {state.data[0].slice(0, 5).map((r) => (
                  <Journey key={r.id} request={r} />
                ))}
              </ul>
            )}
          </section>

          <section className="section" aria-labelledby="map-title">
            <SectionHead id="map-title" title="How a request travels" />
            <div className="panel panel--map">
              <LineMap />
            </div>
          </section>
        </>
      )}
    </>
  );
}

function Journey({ request }: { request: AccessRequest }) {
  return (
    <li>
      <Link to={`/requests/${request.id}`} className="journey">
        <RouteBullet type={request.resource.type} name={request.resource.name} />
        <span className="journey__name">
          <strong>{request.resource.name}</strong>
          <span className="journey__meta">
            <span className="num">#{request.id}</span> ·{" "}
            <time dateTime={request.requested_at} title={formatDate(request.requested_at)}>
              {timeAgo(request.requested_at)}
            </time>
          </span>
        </span>
        <MiniRoute request={request} />
        <StatusPlate status={request.status} />
        <Icon name="chevronRight" size={16} className="journey__chevron" />
      </Link>
    </li>
  );
}

function summary(mine: AccessRequest[], waiting: AccessRequest[], approver: boolean): string {
  const open = mine.filter((r) => OPEN_STATUSES.includes(r.status)).length;
  const failed = mine.filter((r) => r.status === "failed").length;
  const parts: string[] = [];
  if (approver) {
    parts.push(
      waiting.length === 0
        ? "No request is waiting for your decision."
        : `${plural(waiting.length, "request is", "requests are")} waiting for your decision.`,
    );
  }
  if (mine.length === 0) parts.push("You have not requested anything yet.");
  else {
    parts.push(open === 0 ? "None of your requests is in progress." : `${plural(open, "of your requests is", "of your requests are")} in progress.`);
    if (failed) parts.push(`${failed} failed in Okta and ${failed === 1 ? "needs" : "need"} a retry.`);
  }
  return parts.join(" ");
}
