import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { api, type Health } from "../api/client";
import { useMe } from "../auth/session";
import { useOnChange } from "../lib/events";
import { originOf } from "../lib/nav";
import { useAsync } from "../lib/useAsync";
import { Icon, type IconName } from "./Icon";
import { IdentitySwitcher } from "./IdentitySwitcher";

export function Layout() {
  const me = useMe();
  const location = useLocation();
  const [navOpen, setNavOpen] = useState(false);
  const health = useAsync(() => api.health(), []);
  // Refreshed on navigation and whenever a screen announces a change, so the count
  // follows decisions without polling.
  const waiting = useAsync(
    () =>
      me.is_approver
        ? api.listRequests({ approver_id: me.id, status: "pending" })
        : Promise.resolve([]),
    [me.id, me.is_approver, location.key],
  );
  const reloadWaiting = waiting.reload;
  useOnChange(useCallback(() => reloadWaiting(), [reloadWaiting]));

  const origin = originOf(location);
  const onRequestPage = location.pathname.startsWith("/requests/");

  useEffect(() => setNavOpen(false), [location.pathname]);
  useEffect(() => {
    if (!navOpen) return;
    document.querySelector<HTMLElement>("#rail .nav-item")?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setNavOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);

  return (
    <div className={`app${navOpen ? " app--nav-open" : ""}`}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>

      <header className="topbar">
        <button
          type="button"
          className="topbar__menu"
          onClick={() => setNavOpen((open) => !open)}
          aria-label={navOpen ? "Close menu" : "Open menu"}
          aria-expanded={navOpen}
          aria-controls="rail"
        >
          <Icon name={navOpen ? "x" : "menu"} size={20} />
        </button>
        <Wordmark />
        {health.data && <OktaMode health={health.data} compact />}
      </header>

      <aside id="rail" className="rail" aria-label="Sidebar">
        <div className="rail__brand">
          <Wordmark />
        </div>
        <nav aria-label="Main" className="rail__nav">
          <NavItem to="/" icon="overview" label="Overview" end />
          <NavItem to="/catalog" icon="key" label="Request access" />
          <NavItem
            to="/requests"
            icon="requests"
            label="My requests"
            active={location.pathname === "/requests" || (onRequestPage && origin !== "approvals")}
          />
          {me.is_approver && (
            <NavItem
              to="/inbox"
              icon="inbox"
              label="Approvals"
              count={waiting.data?.length}
              active={location.pathname === "/inbox" || (onRequestPage && origin === "approvals")}
            />
          )}
        </nav>
        <div className="rail__footer">
          {health.data && <OktaMode health={health.data} />}
          <IdentitySwitcher />
        </div>
      </aside>
      <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />

      <main id="main" className="main" tabIndex={-1}>
        <div className="main__inner">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

/** The product mark: two stations on a line. */
export function Wordmark({ size = "md" }: { size?: "md" | "lg" }) {
  return (
    <span className={`wordmark wordmark--${size}`}>
      <svg className="wordmark__mark" viewBox="0 0 32 16" aria-hidden="true" focusable="false">
        <path d="M5 8h22" stroke="currentColor" strokeWidth="3" />
        <circle cx="6" cy="8" r="4.5" fill="none" stroke="currentColor" strokeWidth="2.5" />
        <circle cx="26" cy="8" r="5.5" fill="currentColor" />
      </svg>
      <span className="wordmark__name">Access Ledger</span>
    </span>
  );
}

function OktaMode({ health, compact = false }: { health: Health; compact?: boolean }) {
  const real = health.okta === "real";
  return (
    <div className={`okta-mode okta-mode--${real ? "real" : "simulated"}${compact ? " okta-mode--compact" : ""}`}>
      <span className="okta-mode__dot" aria-hidden="true" />
      <span className="okta-mode__text">
        <span className="okta-mode__title">{real ? "Live Okta org" : "Okta simulated"}</span>
        {!compact && (
          <span className="okta-mode__hint">
            {real ? "Approvals change real access" : "Nothing is written to Okta"}
          </span>
        )}
      </span>
    </div>
  );
}

function NavItem({
  to,
  icon,
  label,
  count,
  end,
  active,
}: {
  to: string;
  icon: IconName;
  label: string;
  count?: number;
  end?: boolean;
  /** Overrides the URL match, for pages reached from more than one section. */
  active?: boolean;
}) {
  const body = (
    <>
      <Icon name={icon} size={18} />
      <span className="nav-item__label">{label}</span>
      {count ? (
        <span className="nav-item__count">
          {count}
          <span className="visually-hidden"> waiting</span>
        </span>
      ) : null}
    </>
  );
  if (active !== undefined) {
    return (
      <Link to={to} className="nav-item" aria-current={active ? "page" : undefined}>
        {body}
      </Link>
    );
  }
  return (
    <NavLink to={to} end={end} className="nav-item">
      {body}
    </NavLink>
  );
}
