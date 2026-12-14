import { NavLink, Outlet } from "react-router-dom";

import { useMe } from "../auth/session";
import { IdentitySwitcher } from "./IdentitySwitcher";

export function Layout() {
  const me = useMe();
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
