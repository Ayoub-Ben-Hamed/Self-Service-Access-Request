import { NavLink, Outlet } from "react-router-dom";

import { api } from "../api/client";
import { useMe } from "../auth/session";
import { useAsync } from "../lib/useAsync";
import { IdentitySwitcher } from "./IdentitySwitcher";

export function Layout() {
  const me = useMe();
  const health = useAsync(() => api.health(), []);
  const okta = health.data?.okta;
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <DemoBanner />
      <header className="masthead">
        <div className="masthead__inner">
          <NavLink to="/" className="brand">
            <span className="brand__mark" aria-hidden="true">
              L
            </span>
            Access Ledger
          </NavLink>
          <nav aria-label="Main" className="nav">
            <NavLink to="/" end>
              Catalog
            </NavLink>
            <NavLink to="/requests" end>
              My requests
            </NavLink>
            {me.is_approver && <NavLink to="/inbox">Approvals</NavLink>}
          </nav>
          <IdentitySwitcher />
        </div>
      </header>
      <main id="main" className="page">
        <Outlet />
      </main>
      <footer className="colophon">
        Every request, decision and Okta call is written to an append-only audit trail.
        {okta && (
          <span className={`okta-mode okta-mode--${okta}`}>
            {okta === "real"
              ? "Okta: connected to a real org"
              : "Okta: simulated in memory, nothing is written to Okta"}
          </span>
        )}
      </footer>
    </div>
  );
}

export function DemoBanner() {
  return (
    <p className="demo-banner">
      <strong>Demo mode, no sign-in.</strong> You pick which person to act as. In production this
      is replaced by Okta sign-in.
    </p>
  );
}
