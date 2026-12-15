import { describe, expect, it } from "vitest";

import type { AccessRequest, RequestStatus } from "../api/types";
import { routeFor, whereNow } from "./route";

function request(status: RequestStatus, extra: Partial<AccessRequest> = {}): AccessRequest {
  return {
    id: 7,
    status,
    justification: "Q4 budget review",
    decision_note: null,
    failure_reason: null,
    provisioning_attempts: 0,
    requested_at: "2026-12-15T10:00:00Z",
    decided_at: status === "pending" ? null : "2026-12-15T10:05:00Z",
    provisioned_at: status === "provisioned" ? "2026-12-15T10:05:02Z" : null,
    requester: { id: 3, email: "carol@example.com", display_name: "Carol Diaz" },
    resource: { id: 2, type: "group", name: "Finance Readers" },
    approver: { id: 2, email: "bob@example.com", display_name: "Bob Approver" },
    ...extra,
  };
}

const states = (status: RequestStatus, extra?: Partial<AccessRequest>) =>
  routeFor(request(status, extra)).map((s) => s.state);
const arrivals = (status: RequestStatus) => routeFor(request(status)).map((s) => s.arrival);

describe("routeFor", () => {
  it("stops at review while pending, with the approver named", () => {
    expect(states("pending")).toEqual(["done", "current", "upcoming", "upcoming"]);
    expect(routeFor(request("pending"))[1].detail).toBe("Waiting for Bob Approver");
    expect(arrivals("pending")).toEqual([null, "travelled", "open", "open"]);
  });

  it("ends the line at review when denied and closes the rest", () => {
    expect(states("denied")).toEqual(["done", "stop", "skipped", "skipped"]);
    expect(arrivals("denied")).toEqual([null, "travelled", "closed", "closed"]);
  });

  it("shows the line moving into Okta while provisioning", () => {
    expect(states("provisioning")).toEqual(["done", "done", "current", "upcoming"]);
    expect(arrivals("provisioning")).toEqual([null, "travelled", "moving", "open"]);
    expect(routeFor(request("provisioning", { provisioning_attempts: 2 }))[2].detail).toBe("Retrying the API call");
  });

  it("marks Okta as the failure point and keeps Granted reachable by a retry", () => {
    expect(states("failed", { provisioning_attempts: 3 })).toEqual(["done", "done", "error", "upcoming"]);
    expect(routeFor(request("failed", { provisioning_attempts: 3 }))[2].detail).toBe("After 3 attempts");
  });

  it("arrives at Granted with the Okta action named by resource type", () => {
    expect(states("provisioned")).toEqual(["done", "done", "done", "terminus"]);
    expect(routeFor(request("provisioned"))[2].detail).toBe("Added to the group");
    const app = request("provisioned", { resource: { id: 1, type: "app", name: "Expense App" } });
    expect(routeFor(app)[2].detail).toBe("Assigned to the app");
  });
});

describe("viewer wording", () => {
  it("says you when the viewer is the approver or the requester", () => {
    expect(whereNow(request("pending"), 2)).toBe("Waiting for you");
    expect(whereNow(request("denied"), 2)).toBe("Denied by you");
    expect(whereNow(request("failed"), 2)).toBe("Okta refused; you can retry");
    expect(routeFor(request("pending"), 3)[0].detail).toBe("By you");
    expect(routeFor(request("pending"), 99)[1].detail).toBe("Waiting for Bob Approver");
  });
});

describe("whereNow", () => {
  it("says who acts next for every status", () => {
    expect(whereNow(request("pending"))).toBe("Waiting for Bob Approver");
    expect(whereNow(request("failed"))).toBe("Okta refused; Bob Approver can retry");
    expect(whereNow(request("provisioned"))).toBe("Access is active in Okta");
  });
});
