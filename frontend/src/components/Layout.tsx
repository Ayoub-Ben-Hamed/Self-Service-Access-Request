import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { api } from "../api/client";
import { useMe } from "../auth/session";
import { useAsync } from "../lib/useAsync";
import { Icon, type IconName } from "./Icon";
import { IdentitySwitcher } from "./IdentitySwitcher";

export function Layout() {
  const me = useMe();
  const location = useLocation();
  const [navOpen, setNavOpen] = useState(false);
  const health = useAsync(() => api.health(), []);
  // Refreshed on every navigation, so the badge follows decisions without polling.
  const waiting = useAsync(
    () =>
      me.is_approver
        ? api.listRequests({ approver_id: me.id, status: "pending" })
        : Promise.resolve([]),
    [me.id, me.is_approver, location.key],
  );

  useEffect(() => setNavOpen(false), [location.pathname]);

  return (
    <div className={`app${navOpen ? " app--nav-open" : ""}`}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>

      <header className="topbar">
        <button
          type="button"
          className="icon-btn"
          onClick={() => setNavOpen((open) => !open)}
          aria-label={navOpen ? "Close menu" : "Open menu"}
          aria-expanded={navOpen}
          aria-controls="sidebar"
        >
          <Icon name={navOpen ? "x" : "menu"} size={20} />
        </button>
        <Brand />
        <span className="demo-chip">Demo</span>
      </header>

      <aside id="sidebar" className="sidebar" aria-label="Sidebar">
        <div className="sidebar__brand">
          <Brand />
        </div>
        <nav aria-label="Main" className="sidebar__nav">
          <NavItem to="/" icon="overview" label="Overview" end />
          <NavItem to="/catalog" icon="catalog" label="Request access" />
          <NavItem to="/requests" icon="requests" label="My requests" end />
          {me.is_approver && (
            <NavItem to="/inbox" icon="inbox" label="Approvals" count={waiting.data?.length} />
          )}
        </nav>
        <div className="sidebar__footer">
          {health.data && (
            <div className={`env env--${health.data.okta}`}>
              <span className="env__dot" aria-hidden="true" />
              <span>
                {health.data.okta === "real" ? "Connected to Okta" : "Okta simulated"}
                <small>
                  {health.data.okta === "real"
                    ? "Approvals change your real org"
                    : "Nothing is written to Okta"}
                </small>
              </span>
            </div>
          )}
          <IdentitySwitcher />
        </div>
      </aside>
      <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />

      <main id="main" className="main">
        <div className="main__inner">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

export function Brand() {
  return (
    <span className="brand">
      <span className="brand__mark" aria-hidden="true">
        <Icon name="key" size={16} />
      </span>
      <span className="brand__name">Access Ledger</span>
    </span>
  );
}

function NavItem({
  to,
  icon,
  label,
  count,
  end,
}: {
  to: string;
  icon: IconName;
  label: string;
  count?: number;
  end?: boolean;
}) {
  return (
    <NavLink to={to} end={end} className="nav-item">
      <Icon name={icon} size={18} />
      <span className="nav-item__label">{label}</span>
      {count ? (
        <span className="nav-item__count" aria-label={`${count} waiting`}>
          {count}
        </span>
      ) : null}
    </NavLink>
  );
}
