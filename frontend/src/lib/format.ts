import type { AuditEvent, RequestStatus } from "../api/types";

export const JUSTIFICATION_MIN = 10;
export const JUSTIFICATION_MAX = 1000;

/** Each status has a glyph and a word, so it never depends on color alone. */
export const STATUS_META: Record<RequestStatus, { label: string; glyph: string; hint: string }> = {
  pending: { label: "Pending", glyph: "○", hint: "Waiting for the approver" },
  provisioning: { label: "Provisioning", glyph: "◐", hint: "Approved; access is being granted in Okta" },
  provisioned: { label: "Provisioned", glyph: "✓", hint: "Access granted in Okta" },
  denied: { label: "Denied", glyph: "✕", hint: "The approver said no" },
  failed: { label: "Failed", glyph: "!", hint: "Okta refused or did not answer; an approver can retry" },
};

const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function formatDate(iso: string | null): string {
  return iso ? dateTime.format(new Date(iso)) : "";
}

function actorName(event: AuditEvent): string {
  return event.actor?.display_name ?? "System";
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

/** One line of plain language per audit event, plus optional supporting text. */
export function describeEvent(event: AuditEvent): { title: string; body: string | null } {
  const d = event.detail;
  switch (event.event_type) {
    case "request.created":
      return { title: `Requested by ${actorName(event)}`, body: null };
    case "request.approved":
      return { title: `Approved by ${actorName(event)}`, body: text(d.note) };
    case "request.denied":
      return { title: `Denied by ${actorName(event)}`, body: text(d.note) };
    case "request.retried":
      return { title: `Retry started by ${actorName(event)}`, body: text(d.previous_failure) };
    case "provisioning.succeeded":
      return {
        title: d.already_had_access ? "Okta: user already had this access" : "Okta: access granted",
        body: null,
      };
    case "provisioning.failed":
      return { title: "Okta: provisioning failed", body: text(d.reason) ?? text(d.detail) };
    case "provisioning.attempt_failed":
      return {
        title: `Okta: attempt ${d.attempt ?? ""} failed, retrying`.replace("  ", " "),
        body: [
          d.http_status ? `HTTP ${d.http_status}` : "no response",
          text(d.okta_error_code),
          typeof d.wait_seconds === "number" ? `waited ${d.wait_seconds}s` : null,
        ]
          .filter(Boolean)
          .join(", "),
      };
    case "provisioning.recovered":
      return { title: "Picked up again after a restart", body: null };
    default:
      return { title: event.event_type, body: null };
  }
}
