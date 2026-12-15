// Where a request page was opened from, so the sidebar and the back link match the
// person's path (an approver opening a request from Approvals stays "in" Approvals).

import type { Location } from "react-router-dom";

export type Origin = "approvals" | "requests";

export const FROM_APPROVALS = { from: "approvals" as Origin };

export function originOf(location: Location): Origin | null {
  const from = (location.state as { from?: Origin } | null)?.from;
  return from === "approvals" || from === "requests" ? from : null;
}
