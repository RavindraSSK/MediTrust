import "./workspace.css";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext.jsx";
import { useBodyClass } from "../hooks/useBodyClass.js";

export default function DashboardShell({ title, subtitle, userLabel, links = [], children, fixed = false }) {
  useBodyClass(fixed ? "dashboard-page admin-fixed-page" : "dashboard-page");
  const { user, dashboardPath, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <>
      <header className="ws-top">
        <nav aria-label="Workspace">
          <Link className="ws-brand" to={dashboardPath}><img src="/mark.svg" alt="" width="32" height="32" />MediTrust</Link>
          <span className="ws-role">{user.role}</span>
          <span className="ws-name">{userLabel}</span>
          <button id="logoutBtn" className="mini-btn" type="button" onClick={handleLogout}>Logout</button>
        </nav>
      </header>
      <main className="dashboard-shell">
        <section className="dashboard-card">
          <header className="dashboard-header">
            <div>
              <h1 className="dashboard-title">{title}</h1>
              {subtitle ? <p className="dashboard-subtitle">{subtitle}</p> : null}
            </div>
            <div className="dashboard-user-box">
              {links.map((link) => (
                <Link key={link.to} className="mini-btn" to={link.to}>
                  {link.label}
                </Link>
              ))}
            </div>
          </header>
          {children}
        </section>
      </main>
    </>
  );
}
