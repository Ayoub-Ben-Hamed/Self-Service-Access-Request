import { describe, expect, it } from "vitest";

import type { AuditEvent, RequestStatus } from "../api/types";
import { describeEvent, initials, OKTA_MODE_META, STATUS_META, timeAgo } from "./format";

function event(event_type: string, detail: Record<string, unknown> = {}, actor = true): AuditEvent {
  return {
    id: 1,
    request_id: 1,
    actor_id: actor ? 2 : null,
    actor: actor ? { id: 2, email: "bob@example.com", display_name: "Bob" } : null,
    event_type,
    detail,
    created_at: "2026-12-14T10:00:00Z",
  };
}

describe("STATUS_META", () => {
  it("gives every status a distinct icon and word, not only a color", () => {
    const statuses: RequestStatus[] = ["pending", "denied", "provisioning", "provisioned", "failed"];
    expect(new Set(statuses.map((s) => STATUS_META[s].icon)).size).toBe(statuses.length);
    expect(new Set(statuses.map((s) => STATUS_META[s].label)).size).toBe(statuses.length);
  });
});

describe("describeEvent", () => {
  it("names the actor and shows the note", () => {
    expect(describeEvent(event("request.denied", { note: "Use the shared report" }))).toMatchObject({
      title: "Denied by Bob",
      body: "Use the shared report",
    });
  });

  it("labels system actions", () => {
    expect(describeEvent(event("provisioning.succeeded", { already_had_access: true }, false)).title).toBe(
      "Okta: user already had this access",
    );
  });

  it("falls back to the raw type for unknown events", () => {
    expect(describeEvent(event("something.new")).title).toBe("something.new");
  });
});

describe("helpers", () => {
  it("formats relative time", () => {
    const now = Date.parse("2026-12-14T12:00:00Z");
    expect(timeAgo("2026-12-14T11:59:40Z", now)).toBe("just now");
    const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
    expect(timeAgo("2026-12-14T09:00:00Z", now)).toBe(rtf.format(-3, "hour"));
  });

  it("builds initials and ignores parenthesized notes", () => {
    expect(initials("Alice Martin")).toBe("AM");
    expect(initials("Youba Dreezy (Okta test user)")).toBe("YD");
    expect(initials("bob")).toBe("B");
  });
});

describe("OKTA_MODE_META", () => {
  it("never presents an unconfigured backend as working", () => {
    const meta = OKTA_MODE_META.unconfigured;
    expect(meta.tone).toBe("unconfigured");
    expect(meta.title).toMatch(/not configured/i);
    expect(meta.hint).toMatch(/fail/i);
  });

  it("only calls the real org live", () => {
    expect(OKTA_MODE_META.real.title).toMatch(/live/i);
    expect(OKTA_MODE_META.simulated.title).not.toMatch(/live/i);
    expect(OKTA_MODE_META.injected.tone).toBe("simulated");
  });
});
