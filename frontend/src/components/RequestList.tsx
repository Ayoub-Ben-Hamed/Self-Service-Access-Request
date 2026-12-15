import { useNavigate } from "react-router-dom";

import type { AccessRequest } from "../api/types";
import { formatDate, timeAgo } from "../lib/format";
import { Icon } from "./Icon";
import { Avatar, ResourceIcon, StatusBadge, TypeLabel } from "./ui";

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
  return (
    <div className="table-card">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Resource</th>
            <th scope="col">Status</th>
            <th scope="col">{perspective === "approver" ? "Requester" : "Approver"}</th>
            <th scope="col">Requested</th>
            <th scope="col">
              <span className="visually-hidden">Open</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {requests.map((r) => {
            const person = perspective === "approver" ? r.requester : r.approver;
            return (
              <tr key={r.id} onClick={() => navigate(`/requests/${r.id}`)}>
                <td>
                  <div className="cell-resource">
                    <ResourceIcon type={r.resource.type} size="sm" />
                    <div>
                      <a
                        href={`/requests/${r.id}`}
                        className="cell-resource__name"
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          navigate(`/requests/${r.id}`);
                        }}
                      >
                        {r.resource.name}
                      </a>
                      <span className="cell-resource__meta">
                        #{r.id} · <TypeLabel type={r.resource.type} />
                      </span>
                    </div>
                  </div>
                </td>
                <td data-label="Status">
                  <StatusBadge status={r.status} />
                </td>
                <td data-label={perspective === "approver" ? "Requester" : "Approver"}>
                  {person ? (
                    <span className="cell-person">
                      <Avatar name={person.display_name} size="sm" />
                      {person.display_name}
                    </span>
                  ) : (
                    <span className="muted">None</span>
                  )}
                </td>
                <td data-label="Requested">
                  <time dateTime={r.requested_at} title={formatDate(r.requested_at)}>
                    {timeAgo(r.requested_at)}
                  </time>
                </td>
                <td className="cell-chevron">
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
