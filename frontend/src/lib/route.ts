// A request drawn as a route with four stations: Requested, Review, Okta, Granted.
// Pure functions, so the picture and the sentence under it are tested without a browser.

import type { AccessRequest } from "../api/types";

export type StationKey = "requested" | "review" | "okta" | "granted";

/** done: passed. current: the request is here now. error: stopped by a failure.
 *  stop: the line ends here (denied). terminus: arrived (granted). skipped: never served.
 *  upcoming: not reached yet. */
export type StationState = "done" | "current" | "error" | "stop" | "terminus" | "skipped" | "upcoming";

/** How the line reaches a station: travelled, travelling now, not yet, or closed. */
export type SegmentState = "travelled" | "moving" | "open" | "closed";

export type Signal = "waiting" | "moving" | "granted" | "failed" | "denied";

export interface Station {
  key: StationKey;
  name: string;
  detail: string;
  at: string | null;
  state: StationState;
  /** The segment that leads into this station; null for the first one. */
  arrival: SegmentState | null;
}

export const SIGNAL: Record<AccessRequest["status"], Signal> = {
  pending: "waiting",
  provisioning: "moving",
  provisioned: "granted",
  failed: "failed",
  denied: "denied",
};

function attempts(n: number): string {
  return n === 1 ? "1 attempt" : `${n} attempts`;
}

/** The approver's name, or "you" when the viewer is the approver. */
function approverFor(r: AccessRequest, viewerId?: number): string {
  if (r.approver && r.approver.id === viewerId) return "you";
  return r.approver?.display_name ?? "the approver";
}

export function routeFor(r: AccessRequest, viewerId?: number): Station[] {
  const approver = approverFor(r, viewerId);
  const s = r.status;
  const grantVerb = r.resource.type === "app" ? "Assigned to the app" : "Added to the group";

  const review: Omit<Station, "arrival"> =
    s === "pending"
      ? { key: "review", name: "Review", detail: `Waiting for ${approver}`, at: null, state: "current" }
      : s === "denied"
        ? { key: "review", name: "Denied", detail: `By ${approver}`, at: r.decided_at, state: "stop" }
        : { key: "review", name: "Approved", detail: `By ${approver}`, at: r.decided_at, state: "done" };

  const okta: Omit<Station, "arrival"> =
    s === "pending"
      ? { key: "okta", name: "Okta", detail: "After approval", at: null, state: "upcoming" }
      : s === "denied"
        ? { key: "okta", name: "Okta", detail: "Not called", at: null, state: "skipped" }
        : s === "provisioning"
          ? {
              key: "okta",
              name: "Okta",
              detail: r.provisioning_attempts > 0 ? "Retrying the API call" : "Calling the API",
              at: null,
              state: "current",
            }
          : s === "failed"
            ? { key: "okta", name: "Okta refused", detail: `After ${attempts(r.provisioning_attempts)}`, at: null, state: "error" }
            : { key: "okta", name: "Okta", detail: grantVerb, at: r.provisioned_at, state: "done" };

  const granted: Omit<Station, "arrival"> =
    s === "provisioned"
      ? { key: "granted", name: "Granted", detail: "Access is active", at: r.provisioned_at, state: "terminus" }
      : s === "denied"
        ? { key: "granted", name: "Granted", detail: "Not served", at: null, state: "skipped" }
        : s === "failed"
          ? { key: "granted", name: "Granted", detail: "After a retry", at: null, state: "upcoming" }
          : { key: "granted", name: "Granted", detail: "Access active", at: null, state: "upcoming" };

  const stations: Omit<Station, "arrival">[] = [
    { key: "requested", name: "Requested", detail: r.requester.id === viewerId ? "By you" : r.requester.display_name, at: r.requested_at, state: "done" },
    review,
    okta,
    granted,
  ];

  return stations.map((station) => ({ ...station, arrival: arrivalOf(station, stations[0] === station) }));
}

function arrivalOf(station: Omit<Station, "arrival">, first: boolean): SegmentState | null {
  if (first) return null;
  switch (station.state) {
    case "skipped":
      return "closed";
    case "upcoming":
      return "open";
    case "current":
      return station.key === "okta" ? "moving" : "travelled";
    default:
      return "travelled";
  }
}

/** One sentence: where the request is and who acts next. */
export function whereNow(r: AccessRequest, viewerId?: number): string {
  const approver = approverFor(r, viewerId);
  switch (r.status) {
    case "pending":
      return `Waiting for ${approver}`;
    case "provisioning":
      return "Okta is granting access";
    case "provisioned":
      return "Access is active in Okta";
    case "failed":
      return approver === "you" ? "Okta refused; you can retry" : `Okta refused; ${approver} can retry`;
    case "denied":
      return `Denied by ${approver}`;
  }
}
