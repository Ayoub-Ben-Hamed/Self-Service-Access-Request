// Shapes returned by the backend (see backend/app/schemas.py).

export type ResourceType = "app" | "group";
/** GET /health "okta": which gateway the backend uses (see backend/app/okta/factory.py). */
export type OktaMode = "real" | "simulated" | "unconfigured" | "injected";
export type RequestStatus = "pending" | "denied" | "provisioning" | "provisioned" | "failed";

export interface UserSummary {
  id: number;
  email: string;
  display_name: string;
}

export interface User extends UserSummary {
  okta_id: string;
  is_approver: boolean;
  created_at: string;
}

export interface ResourceSummary {
  id: number;
  type: ResourceType;
  name: string;
}

export interface Resource extends ResourceSummary {
  okta_id: string;
  description: string;
  active: boolean;
}

export interface AccessRequest {
  id: number;
  status: RequestStatus;
  justification: string;
  decision_note: string | null;
  failure_reason: string | null;
  provisioning_attempts: number;
  requested_at: string;
  decided_at: string | null;
  provisioned_at: string | null;
  requester: UserSummary;
  resource: ResourceSummary;
  approver: UserSummary | null;
}

export interface AuditEvent {
  id: number;
  request_id: number;
  actor_id: number | null;
  actor: UserSummary | null;
  event_type: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface RequestFilters {
  status?: RequestStatus;
  requester_id?: number;
  resource_id?: number;
  approver_id?: number;
}

export interface Decision {
  decision: "approve" | "deny";
  note?: string;
}
