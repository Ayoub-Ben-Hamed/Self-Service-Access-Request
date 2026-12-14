// The only module that builds HTTP requests. Components call these functions.

import { authHeaders } from "../auth/identity";
import type {
  AccessRequest,
  AuditEvent,
  Decision,
  RequestFilters,
  Resource,
  User,
} from "./types";

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(/\/$/, "");

export interface FieldProblem {
  field: string;
  message: string;
}

/** An error from the API (its error shape) or from the network. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: FieldProblem[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Fetch = typeof fetch;

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  fetchImpl: Fetch = fetch,
): Promise<T> {
  let response: Response;
  try {
    response = await fetchImpl(`${API_BASE_URL}${path}`, {
      method,
      headers: {
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...authHeaders(),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the API. Is the backend running?");
  }

  const text = await response.text();
  const data: unknown = text ? safeJson(text) : null;
  if (!response.ok) {
    const error = (data as { error?: { code?: string; message?: string; details?: FieldProblem[] } })
      ?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `The server answered with HTTP ${response.status}.`,
      error?.details ?? [],
    );
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function query(params: object): string {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== null);
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : "";
}

export interface Health {
  status: "ok";
  database: "ok";
  okta: "real" | "simulated" | "injected";
}

export const api = {
  health: () => request<Health>("GET", "/health"),
  users: () => request<User[]>("GET", "/users"),
  me: () => request<User>("GET", "/users/me"),
  resources: () => request<Resource[]>("GET", "/resources"),
  listRequests: (filters: RequestFilters = {}) =>
    request<AccessRequest[]>("GET", `/requests${query(filters)}`),
  getRequest: (id: number) => request<AccessRequest>("GET", `/requests/${id}`),
  createRequest: (resourceId: number, justification: string) =>
    request<AccessRequest>("POST", "/requests", { resource_id: resourceId, justification }),
  decide: (id: number, decision: Decision) =>
    request<AccessRequest>("POST", `/requests/${id}/decide`, decision),
  retry: (id: number) => request<AccessRequest>("POST", `/requests/${id}/retry`),
  audit: (id: number) => request<AuditEvent[]>("GET", `/requests/${id}/audit`),
};
