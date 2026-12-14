import { describe, expect, it } from "vitest";

import type { AuditEvent, RequestStatus } from "../api/types";
import { describeEvent, STATUS_META } from "./format";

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
  it("gives every status a distinct glyph and word, not only a color", () => {
    const statuses: RequestStatus[] = ["pending", "denied", "provisioning", "provisioned", "failed"];
    const glyphs = new Set(statuses.map((s) => STATUS_META[s].glyph));
    expect(glyphs.size).toBe(statuses.length);
    for (const s of statuses) expect(STATUS_META[s].label.length).toBeGreaterThan(0);
  });
});

describe("describeEvent", () => {
  it("names the actor and shows the note", () => {
    expect(describeEvent(event("request.denied", { note: "Use the shared report" }))).toEqual({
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
