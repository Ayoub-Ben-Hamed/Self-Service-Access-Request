// Who the UI acts as. This is the ONLY place that knows how identity works.
//
// Demo mode: there is no login. The person picks a user, and every API call carries
// the X-Demo-User-Id header (accepted by the backend only when APP_ENV is dev or test).
// Replacing this with Okta OIDC means: sign in with Authorization Code + PKCE, keep the
// access token here, and return {Authorization: "Bearer <token>"} from authHeaders().
// Components only use useIdentity() and never touch headers.

import { useSyncExternalStore } from "react";

const STORAGE_KEY = "access-ledger.demo-user-id";
const listeners = new Set<() => void>();

function readInitial(): number | null {
  // ?as=<id> in the URL picks a user directly (handy for demos and screenshots).
  const fromUrl = new URLSearchParams(window.location.search).get("as");
  const raw = fromUrl ?? safeGet();
  const id = raw ? Number(raw) : NaN;
  return Number.isInteger(id) && id > 0 ? id : null;
}

function safeGet(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

let currentUserId: number | null = typeof window === "undefined" ? null : readInitial();

export function getCurrentUserId(): number | null {
  return currentUserId;
}

export function setCurrentUserId(id: number | null): void {
  currentUserId = id;
  try {
    if (id === null) window.localStorage.removeItem(STORAGE_KEY);
    else window.localStorage.setItem(STORAGE_KEY, String(id));
  } catch {
    // Storage can be blocked (private mode); the choice then lasts for this tab only.
  }
  listeners.forEach((notify) => notify());
}

export function authHeaders(): Record<string, string> {
  return currentUserId === null ? {} : { "X-Demo-User-Id": String(currentUserId) };
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify);
  return () => listeners.delete(notify);
}

export function useCurrentUserId(): number | null {
  return useSyncExternalStore(subscribe, getCurrentUserId);
}
