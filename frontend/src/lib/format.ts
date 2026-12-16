import type { IconName } from "../components/Icon";
import type { AuditEvent, OktaMode, RequestStatus } from "../api/types";

export const JUSTIFICATION_MIN = 10;
export const JUSTIFICATION_MAX = 1000;

export type Tone = "neutral" | "info" | "warning" | "success" | "danger" | "accent";

/** How the UI names the backend's Okta mode. "unconfigured" must never read as working. */
export const OKTA_MODE_META: Record<
  OktaMode,
  { tone: "real" | "simulated" | "unconfigured"; title: string; hint: string; sentence: string }
> = {
  real: {
    tone: "real",
    title: "Live Okta org",
    hint: "Approvals change real access",
    sentence: "Connected to a live Okta org: approvals change real access.",
  },
  simulated: {
    tone: "simulated",
    title: "Okta simulated",
    hint: "Nothing is written to Okta",
    sentence: "Okta is simulated here: nothing is written to an Okta org.",
  },
  injected: {
    tone: "simulated",
    title: "Okta simulated",
    hint: "Nothing is written to Okta",
    sentence: "Okta is simulated here: nothing is written to an Okta org.",
  },
  unconfigured: {
    tone: "unconfigured",
    title: "Okta not configured",
    hint: "Approvals will fail until it is set up",
    sentence: "Okta is not configured: approvals end in Failed with the reason, until it is set up.",
  },
};

/** Each status has an icon and a word, so it never depends on color alone. */
export const STATUS_META: Record<
  RequestStatus,
  { label: string; icon: IconName; tone: Tone; hint: string }
> = {
  pending: { label: "Pending", icon: "clock", tone: "warning", hint: "Waiting for the approver" },
  provisioning: {
    label: "Provisioning",
    icon: "spinner",
    tone: "info",
    hint: "Approved; access is being granted in Okta",
  },
  provisioned: { label: "Granted", icon: "check", tone: "success", hint: "Access is active in Okta" },
  denied: { label: "Denied", icon: "ban", tone: "neutral", hint: "The approver declined the request" },
  failed: {
    label: "Failed",
    icon: "alert",
    tone: "danger",
    hint: "Okta refused or did not answer; the approver can retry",
  },
};

export const OPEN_STATUSES: RequestStatus[] = ["pending", "provisioning"];

const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function formatDate(iso: string | null): string {
  return iso ? dateTime.format(new Date(iso)) : "";
}

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

/** "3 minutes ago", "yesterday". `now` is injectable for tests. */
export function timeAgo(iso: string | null, now: number = Date.now()): string {
  if (!iso) return "";
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [
    ["year", 31536000],
    ["month", 2592000],
    ["week", 604800],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [unit, size] of steps) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

export function initials(name: string): string {
  const parts = name.replace(/\(.*?\)/g, "").trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

function actorName(event: AuditEvent): string {
  return event.actor?.display_name ?? "System";
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

export interface EventView {
  title: string;
  body: string | null;
  icon: IconName;
  tone: Tone;
}

/** One line of plain language per audit event, plus optional supporting text. */
export function describeEvent(event: AuditEvent): EventView {
  const d = event.detail;
  switch (event.event_type) {
    case "request.created":
      return { title: `Requested by ${actorName(event)}`, body: null, icon: "send", tone: "accent" };
    case "request.approved":
      return { title: `Approved by ${actorName(event)}`, body: text(d.note), icon: "check", tone: "success" };
    case "request.denied":
      return { title: `Denied by ${actorName(event)}`, body: text(d.note), icon: "ban", tone: "neutral" };
    case "request.retried":
      return { title: `Retry started by ${actorName(event)}`, body: null, icon: "refresh", tone: "info" };
    case "provisioning.succeeded":
      return {
        title: d.already_had_access ? "Okta: user already had this access" : "Okta: access granted",
        body: null,
        icon: "shield",
        tone: "success",
      };
    case "provisioning.failed":
      return {
        title: "Okta: provisioning failed",
        body: text(d.reason) ?? text(d.detail),
        icon: "alert",
        tone: "danger",
      };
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
        icon: "clock",
        tone: "warning",
      };
    case "provisioning.recovered":
      return { title: "Picked up again after a restart", body: null, icon: "history", tone: "info" };
    default:
      return { title: event.event_type, body: null, icon: "info", tone: "neutral" };
  }
}
