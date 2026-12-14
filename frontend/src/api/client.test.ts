import { describe, expect, it } from "vitest";

import { ApiError, request } from "./client";

function fakeFetch(status: number, body: unknown): typeof fetch {
  return (async () =>
    new Response(body === undefined ? "" : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    })) as typeof fetch;
}

async function failure(call: Promise<unknown>): Promise<ApiError> {
  try {
    await call;
  } catch (e) {
    return e as ApiError;
  }
  throw new Error("expected the call to fail");
}

describe("request", () => {
  it("returns parsed JSON on success", async () => {
    await expect(request("GET", "/health", undefined, fakeFetch(200, { status: "ok" }))).resolves.toEqual({
      status: "ok",
    });
  });

  it("turns the API error shape into an ApiError with code and message", async () => {
    const body = { error: { code: "self_approval_forbidden", message: "You cannot decide on your own request" } };
    const error = await failure(request("POST", "/requests/1/decide", {}, fakeFetch(403, body)));
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 403, code: "self_approval_forbidden" });
    expect(error.message).toBe("You cannot decide on your own request");
  });

  it("keeps validation details", async () => {
    const body = {
      error: {
        code: "validation_error",
        message: "The request is invalid",
        details: [{ field: "body.justification", message: "too short" }],
      },
    };
    const error = await failure(request("POST", "/requests", {}, fakeFetch(422, body)));
    expect(error.details).toEqual([{ field: "body.justification", message: "too short" }]);
  });

  it("explains network failures in plain words", async () => {
    const failing = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;
    const error = await failure(request("GET", "/users", undefined, failing));
    expect(error).toMatchObject({ code: "network_error", status: 0 });
    expect(error.message).toMatch(/Cannot reach the API/);
  });
});
