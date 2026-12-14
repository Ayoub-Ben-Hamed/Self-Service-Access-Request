import { Link } from "react-router-dom";

import type { AccessRequest } from "../api/types";
import { formatDate } from "../lib/format";
import { StatusStamp, TypeTag } from "./ui";

/** A ledger of requests. `perspective` decides whether the requester or approver is shown. */
export function RequestList({
  requests,
  perspective,
}: {
  requests: AccessRequest[];
  perspective: "requester" | "approver";
}) {
  return (
    <ol className="ledger">
      {requests.map((r) => (
        <li key={r.id} className="ledger__row">
          <Link to={`/requests/${r.id}`} className="ledger__link">
            <span className="ledger__id">#{r.id}</span>
            <span className="ledger__main">
              <span className="ledger__title">
                <TypeTag type={r.resource.type} /> {r.resource.name}
              </span>
              <span className="ledger__sub">
                {perspective === "approver"
                  ? `${r.requester.display_name}: "${truncate(r.justification, 90)}"`
                  : `Approver: ${r.approver?.display_name ?? "none"}`}
              </span>
            </span>
            <time className="ledger__date" dateTime={r.requested_at}>
              {formatDate(r.requested_at)}
            </time>
            <StatusStamp status={r.status} />
          </Link>
        </li>
      ))}
    </ol>
  );
}

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}
