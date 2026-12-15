import type { ReactNode } from "react";

import { ApiError } from "../api/client";
import type { RequestStatus, ResourceType } from "../api/types";
import { initials, STATUS_META, type Tone } from "../lib/format";
import { Icon, type IconName } from "./Icon";

export function StatusBadge({ status, size = "md" }: { status: RequestStatus; size?: "md" | "lg" }) {
  const meta = STATUS_META[status];
  return (
    <span className={`badge badge--${meta.tone} badge--${size}`} title={meta.hint}>
      <Icon name={meta.icon} size={size === "lg" ? 15 : 13} className={status === "provisioning" ? "spin" : undefined} />
      {meta.label}
    </span>
  );
}

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge badge--${tone}`}>{children}</span>;
}

export function ResourceIcon({ type, size = "md" }: { type: ResourceType; size?: "sm" | "md" | "lg" }) {
  return (
    <span className={`resource-icon resource-icon--${type} resource-icon--${size}`} aria-hidden="true">
      <Icon name={type === "app" ? "app" : "group"} size={size === "lg" ? 24 : size === "sm" ? 15 : 19} />
    </span>
  );
}

export function TypeLabel({ type }: { type: ResourceType }) {
  return <span className="type-label">{type === "app" ? "Application" : "Group"}</span>;
}

export function Avatar({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  // A stable hue per name, so the same person always has the same color.
  const hue = [...name].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % 360;
  return (
    <span
      className={`avatar avatar--${size}`}
      style={{ background: `hsl(${hue} 60% 92%)`, color: `hsl(${hue} 45% 32%)` }}
      aria-hidden="true"
    >
      {initials(name)}
    </span>
  );
}

export function Spinner({ label }: { label: string }) {
  return (
    <span className="spinner" role="status">
      <Icon name="spinner" className="spin" />
      <span>{label}</span>
    </span>
  );
}

export function Skeleton({ lines = 3, card = false }: { lines?: number; card?: boolean }) {
  return (
    <div className={card ? "skeleton-card" : "skeleton-stack"} aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="skeleton" style={{ width: `${100 - i * 15}%` }} />
      ))}
    </div>
  );
}

export function LoadingBlock({ what }: { what: string }) {
  return (
    <div className="loading-block">
      <span className="visually-hidden" role="status">
        Loading {what}
      </span>
      <Skeleton card lines={3} />
      <Skeleton card lines={2} />
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  action,
}: {
  icon: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="empty__icon">
        <Icon name={icon} size={22} />
      </span>
      <p className="empty__title">{title}</p>
      {children && <p className="empty__body">{children}</p>}
      {action && <div className="empty__action">{action}</div>}
    </div>
  );
}

export function Callout({
  tone,
  icon,
  title,
  children,
  role,
}: {
  tone: Tone;
  icon: IconName;
  title?: ReactNode;
  children?: ReactNode;
  role?: "alert" | "status";
}) {
  return (
    <div className={`callout callout--${tone}`} role={role}>
      <Icon name={icon} size={18} className="callout__icon" />
      <div className="callout__content">
        {title && <p className="callout__title">{title}</p>}
        {children && <div className="callout__body">{children}</div>}
      </div>
    </div>
  );
}

export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <Callout tone="danger" icon="alert" title={error.message} role="alert">
      {error.details.length > 0 && (
        <ul className="callout__list">
          {error.details.map((d) => (
            <li key={d.field}>
              <strong>{d.field.replace(/^body\./, "")}</strong>: {d.message}
            </li>
          ))}
        </ul>
      )}
      <p className="callout__meta">
        <code>{error.code}</code>
        {error.status ? ` · HTTP ${error.status}` : ""}
        {onRetry && (
          <button type="button" className="link-button" onClick={onRetry}>
            Try again
          </button>
        )}
      </p>
    </Callout>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  back,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  back?: ReactNode;
}) {
  return (
    <header className="page-header">
      {back && <div className="page-header__back">{back}</div>}
      <div className="page-header__row">
        <div className="page-header__text">
          <h1>{title}</h1>
          {description && <p className="page-header__description">{description}</p>}
        </div>
        {actions && <div className="page-header__actions">{actions}</div>}
      </div>
    </header>
  );
}

export function RefreshButton({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button type="button" className="btn btn--secondary" onClick={onClick} disabled={busy}>
      <Icon name="refresh" size={16} className={busy ? "spin" : undefined} />
      Refresh
    </button>
  );
}
