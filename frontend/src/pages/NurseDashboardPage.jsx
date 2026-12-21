import { useCallback, useEffect, useRef, useState } from "react";

import { escalateCase, fetchDashboardSummary, fetchExplainability, fetchRecentPredictions, fetchTriageQueue } from "../api/endpoints.js";
import "./workflow.css";
import { useAuth } from "../auth/AuthContext.jsx";
import DashboardShell from "../components/DashboardShell.jsx";
import ExplainabilityModal from "../components/ExplainabilityModal.jsx";
import StatsGrid from "../components/StatsGrid.jsx";
import TriageQueueTable from "../components/TriageQueueTable.jsx";
import { errorMessage, formatDateTime, formatRiskPercent } from "../lib/format.js";

export default function NurseDashboardPage() {
  const { displayName } = useAuth();
  const [summary, setSummary] = useState({});
  const [recent, setRecent] = useState([]);
  const [queue, setQueue] = useState([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState({ text: "", type: "info" });
  const [selectedCaseId, setSelectedCaseId] = useState(null);
  const [busyCaseId, setBusyCaseId] = useState(null);
  const [modal, setModal] = useState({ open: false, loading: false, data: null });

  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [errorText, setErrorText] = useState("");
  const [updated, setUpdated] = useState("");
  const modalRequest = useRef(0);
  const sequence = useRef(0);

  const load = useCallback(async () => {
    const request = ++sequence.current;
    setLoading(true);
    setErrorText("");
    try {
      const [summaryData, recentData, queueData] = await Promise.all([fetchDashboardSummary(), fetchRecentPredictions(), fetchTriageQueue()]);
      if (request !== sequence.current) return;
      setUpdated(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      setSummary(summaryData);
      setRecent(recentData);
      setQueue(queueData);
    } catch (error) {
      if (request === sequence.current) setErrorText(errorMessage(error, "Unable to refresh. Please retry."));
    } finally {
      if (request === sequence.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const [band, setBand] = useState("all");
  const [pending, setPending] = useState(null);
  const visible = queue.filter((item) =>
    (band === "all" || item.risk_level === band) &&
    (status === "all" || (status === "sent" ? item.escalated : !item.escalated && ["High", "Medium"].includes(item.risk_level))) &&
    [item.patient_name, item.full_name, "#" + item.id, item.patient_id].some(value =>
      String(value ?? "").toLowerCase().includes(search.trim().toLowerCase()))
  );

  const handleEscalate = async (item) => {
    if (busyCaseId != null) return;
    setBusyCaseId(item.id);
    setSelectedCaseId(item.id);
    setMessage({ text: `Escalating case #${item.id}...`, type: "info" });
    try {
      const data = await escalateCase(item.id);
      setMessage({ text: data.message || "Case escalated to doctor for review.", type: data.ok ? "success" : "warning" });
      setPending(null);
      await load();
    } catch (error) {
      setMessage({ text: errorMessage(error, "Unable to escalate case."), type: "error" });
    } finally {
      setBusyCaseId(null);
    }
  };

  const handleView = async (item) => {
    setSelectedCaseId(item.id);
    const request = ++modalRequest.current;
    setModal({ open: true, loading: true, data: null });
    try {
      const data = await fetchExplainability(item.id);
      if (request !== modalRequest.current) return;
      setModal({ open: true, loading: false, data });
    } catch (error) {
      if (request !== modalRequest.current) return;
      setModal({ open: false, loading: false, data: null });
      setMessage({ text: errorMessage(error, "Unable to load explainability insights."), type: "error" });
    }
  };

  return (
    <DashboardShell
      title="Nurse Dashboard"
      subtitle="Triage workflow and escalation support"
      userLabel={displayName || "Nurse"}
      links={[{ to: "/patients", label: "Patients" }, { to: "/model", label: "Model Card" }, { to: "/change-password", label: "Password" }]}
    >
      <StatsGrid
        stats={[
          { id: "nurseTotalPredictions", label: "Total Predictions", value: summary.total_predictions ?? "—" },
          { id: "nurseUrgentCount", label: "High Risk Cases", value: summary.urgent_cases ?? "—" },
          { id: "nurseLowCount", label: "Low Risk Cases", value: summary.low_cases ?? "—" },
          { id: "nurseOpenEscalations", label: "Awaiting Doctor", value: summary.open_escalations ?? "—" },
        ]}
      />

      <section id="triageQueuePanel" className="panel-box wide-panel wf">
        <div className="wf-head">
          <div>
            <h2>Triage Queue</h2>
            <small>{loading ? "Refreshing…" : errorText ? "Refresh failed" : visible.length + " of " + queue.length + " recent cases · Updated " + updated}</small>
          </div>
          <button className="wf-btn" type="button" disabled={loading || pending != null} onClick={load}>Refresh</button>
          <a href="/assessment" className="wf-btn wf-primary">Start New Patient Assessment</a>
        </div>
        {errorText && <p role="alert">{errorText} Use Refresh to retry.</p>}
        <div className="wf-tools">
          <label>Find a case<input id="nurseSearch" type="search" placeholder="Patient or ID" value={search} onChange={e => setSearch(e.target.value)} /></label>
          <label>Risk band<select id="nurseBand" value={band} onChange={e => setBand(e.target.value)}>
            <option value="all">All bands</option><option>High</option><option>Medium</option><option>Low</option>
          </select></label>
          <label>Handoff<select id="nurseStatus" value={status} onChange={e => setStatus(e.target.value)}>
            <option value="all">All cases</option><option value="ready">Eligible to escalate</option><option value="sent">Escalated</option>
          </select></label>
          <button className="wf-btn" onClick={() => { setSearch(""); setBand("all"); setStatus("all"); }}>Clear filters</button>
        </div>
        <div id="nurseWorkflowMessage" className={`workflow-message workflow-${message.type}`} role="status">{message.text}</div>
        {pending && <div className="wf-confirm" role="group" aria-label="Confirm escalation">
          <div><strong>Send case #{pending.id} to the doctor queue?</strong>
            <small>{pending.patient_name || pending.full_name} · {pending.risk_level} · {formatRiskPercent(pending.risk_probability)}</small>
          </div>
          <button autoFocus className="wf-btn" disabled={busyCaseId != null} onClick={() => setPending(null)}>Cancel</button>
          <button id="confirmEscalation" className="wf-btn wf-primary" disabled={busyCaseId != null} onClick={() => handleEscalate(pending)}>
            {busyCaseId != null ? "Sending…" : "Confirm escalation"}
          </button>
        </div>}
        {!loading && !errorText && (queue.length && !visible.length ?
          <p className="empty-clinical-note">No matching cases. Clear filters to see the full queue.</p> :
          <TriageQueueTable items={visible} selectedCaseId={selectedCaseId} onView={handleView}
            onEscalate={item => { setMessage({ text: "", type: "info" }); setPending(item); }}
            canEscalate={!pending} busyCaseId={busyCaseId} />)}
      </section>

      {!loading && !errorText && <section className="panel-box wide-panel">
        <h2>Recent assessments</h2>
          <ul className="alert-list" id="nurseRecentList">
            {loading ? <li><span>Loading triage queue...</span></li> : null}
            {!loading && !recent.length ? <li><span>No triage results available yet.</span></li> : null}
            {!loading
              ? recent.map((item) => (
                  <li key={item.id}>
                    <strong>{item.patient_name || `Prediction #${item.id}`} • {item.risk_level}</strong>
                    <span>
                      Risk: {formatRiskPercent(item.risk_probability)} • Age: {item.age} • BP: {item.trestbps} • Chol: {item.chol} • {formatDateTime(item.created_at)}
                    </span>
                  </li>
                ))
              : null}
          </ul>
      </section>}

      <ExplainabilityModal open={modal.open} loading={modal.loading} data={modal.data} onClose={() => { modalRequest.current++; setModal({ open: false, loading: false, data: null }); }} />
    </DashboardShell>
  );
}

