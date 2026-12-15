import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import type { RequestStatus, ResourceType } from "../api/types";
import { initials, STATUS_META, type Tone } from "../lib/format";
import { SIGNAL } from "../lib/route";
import { Icon, type IconName } from "./Icon";

/** The status as a signage plate: a solid signal color, an icon and a word. */
export function StatusPlate({ status, size = "md" }: { status: RequestStatus; size?: "md" | "lg" }) {
  const meta = STATUS_META[status];
  return (
    <span className={`plate plate--${SIGNAL[status]} plate--${size}`} title={meta.hint}>
      <Icon
        name={meta.icon}
        size={size === "lg" ? 14 : 12}
        strokeWidth={2.75}
        className={status === "provisioning" ? "spin" : undefined}
      />
      {meta.label}
    </span>
  );
}

export function Tag({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`tag tag--${tone}`}>{children}</span>;
}

/** A resource as a route bullet: a circle for an app, a diamond for a group. */
export function RouteBullet({
  type,
  name,
  size = "md",
}: {
  type: ResourceType;
  name: string;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  const letter = name.trim()[0]?.toUpperCase() ?? "?";
  return (
    <span className={`bullet bullet--${type} bullet--${size}`} aria-hidden="true">
      <span className="bullet__letter">{letter}</span>
    </span>
  );
}

export function TypeLabel({ type }: { type: ResourceType }) {
  return <span className="type-label">{type === "app" ? "App" : "Group"}</span>;
}

export function Avatar({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  return (
    <span className={`avatar avatar--${size}`} aria-hidden="true">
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

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-panel" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton-row">
          <span className="skeleton skeleton--dot" />
          <span className="skeleton" style={{ width: `${46 - i * 6}%` }} />
          <span className="skeleton skeleton--short" />
        </div>
      ))}
    </div>
  );
}

export function LoadingBlock({ what, rows = 3 }: { what: string; rows?: number }) {
  return (
    <div className="loading-block">
      <span className="visually-hidden" role="status">
        Loading {what}
      </span>
      <Skeleton rows={rows} />
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  action,
  compact = false,
}: {
  icon: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`empty${compact ? " empty--compact" : ""}`}>
      <span className="empty__icon">
        <Icon name={icon} size={20} />
      </span>
      <div className="empty__text">
        <p className="empty__title">{title}</p>
        {children && <p className="empty__body">{children}</p>}
      </div>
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
  action,
}: {
  tone: Tone;
  icon: IconName;
  title?: ReactNode;
  children?: ReactNode;
  role?: "alert" | "status";
  action?: ReactNode;
}) {
  return (
    <div className={`callout callout--${tone}`} role={role}>
      <Icon name={icon} size={18} className={`callout__icon${icon === "spinner" ? " spin" : ""}`} />
      <div className="callout__content">
        {title && <p className="callout__title">{title}</p>}
        {children && <div className="callout__body">{children}</div>}
      </div>
      {action && <div className="callout__action">{action}</div>}
    </div>
  );
}

export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <Callout
      tone="danger"
      icon="alert"
      title={error.message}
      role="alert"
      action={
        onRetry && (
          <button type="button" className="btn btn--secondary btn--sm" onClick={onRetry}>
            Try again
          </button>
        )
      }
    >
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
      </p>
    </Callout>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  back,
  lead,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  back?: ReactNode;
  lead?: ReactNode;
}) {
  return (
    <header className="page-header">
      {back && <div className="page-header__back">{back}</div>}
      <div className="page-header__row">
        {lead && <div className="page-header__lead">{lead}</div>}
        <div className="page-header__text">
          <h1>{title}</h1>
          {description && <p className="page-header__description">{description}</p>}
        </div>
        {actions && <div className="page-header__actions">{actions}</div>}
      </div>
    </header>
  );
}

/** A section heading under a heavy black rule, like a sign band. */
export function SectionHead({
  id,
  title,
  count,
  link,
  aside,
}: {
  id?: string;
  title: string;
  count?: number;
  link?: { to: string; label: string };
  aside?: ReactNode;
}) {
  return (
    <div className="section-head">
      <h2 id={id}>
        {title}
        {count !== undefined && <span className="section-head__count">{count}</span>}
      </h2>
      {aside}
      {link && (
        <Link to={link.to} className="arrow-link">
          {link.label}
          <Icon name="arrowRight" size={15} />
        </Link>
      )}
    </div>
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

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n} ${n === 1 ? word : many}`;
}
