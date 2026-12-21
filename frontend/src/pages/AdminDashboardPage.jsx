import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { fetchAdminAuditLog, fetchAdminCases, fetchDashboardSummary, fetchRecentPredictions } from "../api/endpoints.js";
import { useAuth } from "../auth/AuthContext.jsx";
import DashboardShell from "../components/DashboardShell.jsx";
import StatsGrid from "../components/StatsGrid.jsx";
import { errorMessage, formatDateTime, formatRiskPercent } from "../lib/format.js";

export default function AdminDashboardPage() {
  const { displayName } = useAuth();
  const navigate = useNavigate();
  const [summary, setSummary] = useState({});
  const [recent, setRecent] = useState([]);
  const [recentState, setRecentState] = useState("loading");
  const [panel, setPanel] = useState(null);
  const [cases, setCases] = useState([]);
  const [events, setEvents] = useState([]);
  const [message, setMessage] = useState({ text: "", type: "info" });

  const load = useCallback(async () => {
    setRecentState("loading");
    try {
      const [summaryData, recentData] = await Promise.all([fetchDashboardSummary(), fetchRecentPredictions()]);
      setSummary(summaryData);
      setRecent(recentData);
      setRecentState("ready");
    } catch {
      setRecentState("error");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const [query, setQuery] = useState("");
  const request = useRef(0);
  const panelRef = useRef(null);
  const loadPanel = async (name) => {
    const current = ++request.current;
    setPanel(name);
    setQuery("");
    setMessage({ text: "Loading records…", type: "info" });
    try {
      const rows = await (name === "cases" ? fetchAdminCases() : fetchAdminAuditLog());
      if (current !== request.current) return;
      if (name === "cases") setCases(rows);
      else setEvents(rows);
      setMessage({ text: rows.length + " records loaded.", type: "success" });
    } catch (error) {
      if (current === request.current) {
        setMessage({ text: errorMessage(error, "Unable to load records. Try again."), type: "error" });
      }
    }
  };
  useEffect(() => {
    if (panel && message.type === "success") panelRef.current?.focus();
  }, [panel, message]);
  const matches = (...values) => values.some(value =>
    String(value ?? "").toLowerCase().includes(query.trim().toLowerCase())
  );
  const filteredCases = cases.filter(row => matches(row.id, row.patient_name, row.full_name,
    row.risk_level, row.status, row.doctor_decision, row.model_version));
  const filteredEvents = events.filter(row => matches(row.type, row.title, row.description));
  const show = panel && message.type === "success";

  return (
    <DashboardShell
      title="Admin Dashboard"
      subtitle="System monitoring and recent prediction activity"
      userLabel={displayName || "Admin"}
      links={[{ to: "/model", label: "Model Card" }, { to: "/change-password", label: "Password" }]}
    >
      <StatsGrid
        stats={[
          { id: "adminTotalUsers", label: "Total Users", value: recentState !== "ready" ? "—" : summary.total_users ?? "—" },
          { id: "adminPendingUsers", label: "Pending Approvals", value: recentState !== "ready" ? "—" : summary.pending_users ?? "—" },
          { id: "adminTotalPredictions", label: "Total Predictions", value: recentState !== "ready" ? "—" : summary.total_predictions ?? "—" },
          { id: "adminUrgentCount", label: "Urgent Cases", value: recentState !== "ready" ? "—" : summary.urgent_cases ?? "—" },
        ]}
      />

      <section className="dashboard-grid">
        <div className="panel-box">
          <h2>Admin Actions</h2>
          <div className="action-list">
            <button className="action-btn" id="manageUsersBtn" type="button" onClick={() => navigate("/admin/users")}>Manage Users</button>
            <button className="action-btn action-btn-secondary" type="button" onClick={() => navigate("/admin/users/pending")}>Pending approvals{recentState === "ready" && summary.pending_users != null ? " (" + summary.pending_users + ")" : ""}</button>
            <button className="action-btn action-btn-secondary" id="viewPredictionLogsBtn" type="button" onClick={() => loadPanel("cases")}>View Prediction Logs</button>
            <button className="action-btn action-btn-secondary" id="monitorActivityBtn" type="button" onClick={() => loadPanel("activity")}>Monitor Activity</button>
            <button className="action-btn action-btn-secondary" type="button" onClick={() => navigate("/assessment")}>Open Patient Assessment</button>
          </div>
          <div id="adminWorkflowMessage" className={`workflow-message workflow-${message.type}`} role="status">{message.text}</div>
        </div>
        <div className="panel-box">
          <h2>Recent Predictions</h2>
          <ul className="alert-list" id="adminRecentList">
            {recentState === "loading" ? <li><span>Loading recent predictions...</span></li> : null}
            {recentState === "error" ? <li><span>Unable to load dashboard data.</span><button className="mini-btn" type="button" onClick={load}>Retry</button></li> : null}
            {recentState === "ready" && !recent.length ? <li><span>No recent predictions available.</span></li> : null}
            {recentState === "ready"
              ? recent.map((item) => (
                  <li key={item.id}>
                    <strong>
                      {item.full_name || `Prediction #${item.id}`} | {item.risk_level}
                      {item.legacy_model ? <span className="legacy-chip">legacy</span> : null}
                    </strong>
                    <span>
                      Risk: {formatRiskPercent(item.risk_probability)} | Age: {item.age} | BP: {item.trestbps} | Chol: {item.chol} | {formatDateTime(item.created_at)}
                    </span>
                  </li>
                ))
              : null}
          </ul>
        </div>
      </section>

      {show && (
        <div className="ws-filter">
          <input ref={panelRef} type="search" id="adminFilter" aria-label="Filter loaded records"
            placeholder={panel === "cases" ? "Filter by case, risk, decision or model" : "Filter by event or description"}
            value={query} onChange={event => setQuery(event.target.value)} />
          <span role="status">{panel === "cases" ? filteredCases.length : filteredEvents.length} results</span>
          <button className="mini-btn" type="button" onClick={() => loadPanel(panel)}>Refresh</button>
          <button className="mini-btn" type="button" onClick={() => { setPanel(null); setMessage({ type: "info", text: "" }); }}>Close</button>
        </div>
      )}
      {show && panel === "cases" ? (
        <section id="adminCasePanel" className="panel-box wide-panel admin-live-panel">
          <div className="clinical-panel-header">
            <div>
              <h2>Prediction Logs</h2>
              <p>Recent model runs, triage priority, escalation status, and doctor review outcomes.</p>
            </div>
          </div>
          {filteredCases.length ? (
            <div className="clinical-table-wrap">
              <table className="clinical-table ws-records">
                <thead>
                  <tr><th>Case</th><th>Risk</th><th>Probability</th><th>Status</th><th>Decision</th><th>Model</th><th>Created</th></tr>
                </thead>
                <tbody id="adminCaseTableBody">
                  {filteredCases.map((item) => (
                    <tr key={item.id}>
                      <td data-label="Case"><strong>{item.patient_name || item.full_name || `Case #${item.id}`}</strong><span>#{item.id}</span></td>
                      <td data-label="Risk">{item.risk_level || "Unknown"}</td>
                      <td data-label="Probability">{formatRiskPercent(item.risk_probability)}</td>
                      <td data-label="Status">{item.status || "Pending"}</td>
                      <td data-label="Decision">{item.doctor_decision || "Not reviewed"}</td>
                      <td data-label="Model">{item.model_version || "legacy"}</td>
                      <td data-label="Created">{formatDateTime(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div id="adminCaseEmpty" className="empty-clinical-note">{query ? "No matching predictions." : "No prediction logs are available yet."}</div>
          )}
        </section>
      ) : null}

      {show && panel === "activity" ? (
        <section id="adminActivityPanel" className="panel-box wide-panel admin-live-panel">
          <div className="clinical-panel-header">
            <div>
              <h2>Activity Monitor</h2>
              <p>Audit-style view for demo oversight across users, predictions, escalations, and reviews.</p>
            </div>
          </div>
          <ul className="alert-list" id="adminActivityList">
            {!filteredEvents.length ? <li><span>{query ? "No matching events." : "No activity events available yet."}</span></li> : null}
            {filteredEvents.map((item, index) => (
              <li key={`${item.type}-${index}`}>
                <strong>{item.type} | {item.title}</strong>
                <span>{item.description}{item.created_at ? ` | ${formatDateTime(item.created_at)}` : ""}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </DashboardShell>
  );
}
