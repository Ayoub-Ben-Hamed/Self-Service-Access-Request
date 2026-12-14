import type { ReactNode } from "react";

import { ApiError } from "../api/client";
import type { RequestStatus } from "../api/types";
import { STATUS_META } from "../lib/format";

export function StatusStamp({ status, large = false }: { status: RequestStatus; large?: boolean }) {
  const meta = STATUS_META[status];
  return (
    <span className={`stamp stamp--${status}${large ? " stamp--large" : ""}`} title={meta.hint}>
      <span aria-hidden="true" className="stamp__glyph">
        {meta.glyph}
      </span>
      {meta.label}
    </span>
  );
}

export function TypeTag({ type }: { type: "app" | "group" }) {
  return <span className={`type-tag type-tag--${type}`}>{type === "app" ? "App" : "Group"}</span>;
}

export function Loading({ what }: { what: string }) {
  return (
    <p className="state state--loading" role="status">
      Loading {what}...
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state state--empty">
      <p className="state__title">{title}</p>
      {children && <div className="state__body">{children}</div>}
    </div>
  );
}

export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <div className="notice notice--error" role="alert">
      <p className="notice__title">
        <span aria-hidden="true">✕ </span>
        {error.message}
      </p>
      {error.details.length > 0 && (
        <ul className="notice__list">
          {error.details.map((d) => (
            <li key={d.field}>
              <code>{d.field.replace(/^body\./, "")}</code>: {d.message}
            </li>
          ))}
        </ul>
      )}
      <p className="notice__meta">
        Code <code>{error.code}</code>
        {error.status ? ` (HTTP ${error.status})` : ""}
        {onRetry && (
          <button type="button" className="link-button" onClick={onRetry}>
            Try again
          </button>
        )}
      </p>
    </div>
  );
}

export function PageHeader({
  title,
  kicker,
  actions,
}: {
  title: string;
  kicker?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="page-header">
      <div>
        {kicker && <p className="kicker">{kicker}</p>}
        <h1>{title}</h1>
      </div>
      {actions && <div className="page-header__actions">{actions}</div>}
    </header>
  );
}

export function RefreshButton({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button type="button" className="button button--ghost" onClick={onClick} disabled={busy}>
      <span aria-hidden="true">↻</span> {busy ? "Refreshing" : "Refresh"}
    </button>
  );
}
