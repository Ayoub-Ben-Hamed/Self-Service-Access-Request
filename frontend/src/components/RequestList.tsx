import { Link, useNavigate } from "react-router-dom";

import type { AccessRequest } from "../api/types";
import { formatDate, timeAgo } from "../lib/format";
import { FROM_APPROVALS } from "../lib/nav";
import { Icon } from "./Icon";
import { MiniRoute } from "./RouteLine";
import { Avatar, RouteBullet, StatusPlate, TypeLabel } from "./ui";

/** Requests as a table on wide screens and as stacked rows on phones. Whole rows are
 *  clickable; the resource name is the real link for keyboard and screen reader users. */
export function RequestTable({
  requests,
  perspective,
}: {
  requests: AccessRequest[];
  perspective: "requester" | "approver";
}) {
  const navigate = useNavigate();
  const state = perspective === "approver" ? FROM_APPROVALS : undefined;
  const personLabel = perspective === "approver" ? "Requester" : "Approver";
  return (
    <div className="table-panel">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Resource</th>
            <th scope="col">Status</th>
            <th scope="col">Route</th>
            <th scope="col">{personLabel}</th>
            <th scope="col" className="cell-num">
              Requested
            </th>
            <th scope="col">
              <span className="visually-hidden">Open</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {requests.map((r) => {
            const person = perspective === "approver" ? r.requester : r.approver;
            return (
              <tr key={r.id} onClick={() => navigate(`/requests/${r.id}`, { state })}>
                <td>
                  <div className="cell-resource">
                    <RouteBullet type={r.resource.type} name={r.resource.name} size="sm" />
                    <div>
                      <Link to={`/requests/${r.id}`} state={state} className="cell-resource__name" onClick={(e) => e.stopPropagation()}>
                        {r.resource.name}
                      </Link>
                      <span className="cell-resource__meta">
                        <span className="num">#{r.id}</span> · <TypeLabel type={r.resource.type} />
                      </span>
                    </div>
                  </div>
                </td>
                <td data-label="Status">
                  <StatusPlate status={r.status} />
                </td>
                <td data-label="Route" className="cell-route">
                  <MiniRoute request={r} />
                </td>
                <td data-label={personLabel}>
                  {person ? (
                    <span className="cell-person">
                      <Avatar name={person.display_name} size="sm" />
                      {person.display_name}
                    </span>
                  ) : (
                    <span className="muted">None</span>
                  )}
                </td>
                <td data-label="Requested" className="cell-num">
                  <time dateTime={r.requested_at} title={formatDate(r.requested_at)}>
                    {timeAgo(r.requested_at)}
                  </time>
                </td>
                <td className="cell-chevron" aria-hidden="true">
                  <Icon name="chevronRight" size={16} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
