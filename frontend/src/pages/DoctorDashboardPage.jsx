import { useCallback, useEffect, useRef, useState } from "react";

import { fetchDashboardSummary, fetchDoctorEscalations, fetchExplainability, fetchUrgentCases, saveDoctorDecision } from "../api/endpoints.js";
import "./workflow.css";
import { useAuth } from "../auth/AuthContext.jsx";
import DashboardShell from "../components/DashboardShell.jsx";
import ExplainabilityModal from "../components/ExplainabilityModal.jsx";
import StatsGrid from "../components/StatsGrid.jsx";
import { buildDoctorAlertMessage, errorMessage, formatDateTime, formatNumber, formatRiskPercent } from "../lib/format.js";

const DECISIONS = [
  ["Immediate physician review", "Immediate Review"],
  ["Priority monitoring", "Priority Monitoring"],
  ["Routine follow-up", "Routine Follow-up"],
];

export default function DoctorDashboardPage() {
  const { user, displayName } = useAuth();
  const [summary, setSummary] = useState({});
  const [urgent, setUrgent] = useState([]);
  const [escalations, setEscalations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState({ text: "", type: "info" });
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
      const [summaryData, urgentData, escalationData] = await Promise.all([fetchDashboardSummary(), fetchUrgentCases(), fetchDoctorEscalations()]);
      if (request !== sequence.current) return;
      setUpdated(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      setSummary(summaryData);
      setUrgent(urgentData);
      setEscalations(escalationData);

    } catch (error) {
      if (request === sequence.current) setErrorText(errorMessage(error, "Unable to refresh. Please retry."));
    } finally {
      if (request === sequence.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const urgentIds = new Set(urgent.map(item => item.id));
  const sentIds = new Set(escalations.map(item => item.id));
  const cases = [
    ...escalations.filter(item => item.status !== "Reviewed"),
    ...urgent.filter(item => !sentIds.has(item.id)),
    ...escalations.filter(item => item.status === "Reviewed"),
  ];
  const visible = cases.filter(item =>
    (status === "all" || (status === "urgent" && urgentIds.has(item.id)) ||
      (status === "reviewed" && item.status === "Reviewed") ||
      (status === "open" && item.escalation_id && item.status !== "Reviewed")) &&
    [item.patient_name, item.full_name, "#" + item.id].some(value =>
      String(value ?? "").toLowerCase().includes(search.trim().toLowerCase()))
  );
  const selectedCase = visible.find(item => item.id === selectedId) || visible[0];
  const key = selectedCase?.escalation_id;
  const draft = drafts[key] || { note: selectedCase?.doctor_note || "", decision: "" };
  const updateDraft = patch => setDrafts(old => ({ ...old, [key]: { ...draft, ...patch } }));

  const openExplainability = async () => {
    if (!selectedCase?.id) {
      setMessage({ text: "Select a case before viewing explainability insights.", type: "warning" });
      return;
    }
    const request = ++modalRequest.current;
    setModal({ open: true, loading: true, data: null });
    try {
      const data = await fetchExplainability(selectedCase.id);
      if (request !== modalRequest.current) return;
      setModal({ open: true, loading: false, data });
      setMessage({ text: "Explainability insights loaded.", type: "success" });
    } catch (error) {
      if (request !== modalRequest.current) return;
      setModal({ open: false, loading: false, data: null });
      setMessage({ text: errorMessage(error, "Unable to load explainability insights."), type: "error" });
    }
  };

  const saveDecision = async (decision) => {
    if (!selectedCase?.escalation_id) {
      setMessage({ text: "Select a nurse-escalated case before saving a decision.", type: "warning" });
      return;
    }
    if (saving || !decision) return;
    setSaving(true);
    setMessage({ text: "Saving triage decision...", type: "info" });
    try {
      await saveDoctorDecision(selectedCase.escalation_id, decision, draft.note.trim());
      setDrafts(old => ({ ...old, [key]: undefined }));
      setMessage({ text: "Doctor triage decision saved. Case #" + selectedCase.id, type: "success" });
      await load();
    } catch (error) {
      setMessage({ text: errorMessage(error, "Unable to save triage decision."), type: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardShell
      title="Doctor Dashboard"
      subtitle="Full clinical review and urgent case visibility"
      userLabel={displayName ? `Dr. ${displayName}` : "Doctor"}
      links={[{ to: "/patients", label: "Patients" }, { to: "/model", label: "Model Card" }, { to: "/change-password", label: "Password" }]}
    >
      <StatsGrid
        stats={[
          { id: "doctorUrgentCount", label: "Urgent Cases", value: summary.urgent_cases ?? "—" },
          { id: "doctorTotalPredictions", label: "Total Predictions", value: summary.total_predictions ?? "—" },
          { id: "doctorMediumCount", label: "Medium Risk", value: summary.medium_cases ?? "—" },
          { id: "doctorOpenEscalations", label: "Open Escalations", value: summary.open_escalations ?? "—" },
        ]}
      />

      <section className="panel-box wide-panel wf">
        <div className="wf-head">
          <div><h2>Review queue</h2>
            <small>{loading ? "Refreshing…" : errorText ? "Refresh failed" : visible.length + " of " + cases.length + " cases · Updated " + updated}</small>
          </div>
          <button className="wf-btn" disabled={loading || saving} onClick={load}>Refresh</button>
          <a className="wf-btn wf-primary" href="/assessment">Open Patient Assessment</a>
        </div>
        {errorText && <p role="alert">{errorText} Use Refresh to retry.</p>}
        <div className="wf-tools">
          <label>Find a case<input id="doctorSearch" disabled={saving} type="search" value={search} placeholder="Patient or case ID" onChange={e => setSearch(e.target.value)} /></label>
          <label>Queue<select id="doctorStatus" value={status} disabled={saving} onChange={e => setStatus(e.target.value)}>
            <option value="all">All cases</option><option value="open">Open nurse escalations</option>
            <option value="urgent">Urgent clinical alerts</option><option value="reviewed">Reviewed</option>
          </select></label>
          <button className="wf-btn" disabled={saving} onClick={() => { setStatus("all"); setSearch(""); }}>Clear filters</button>
        </div>
        <div id="doctorWorkflowMessage" className={`workflow-message workflow-${message.type}`} role="status">{message.text}</div>
        {!errorText && !loading && <div className="wf-split">
          <div className="wf-list" aria-label="Case list" role="group">
            {!visible.length && <p>{cases.length ? "No matching cases. Try clearing filters." : "No urgent alerts or nurse escalations."}</p>}
            {visible.map(item => (
              <button key={item.id} data-case-id={item.id} disabled={saving} aria-pressed={item.id === selectedCase?.id}
                onClick={() => { setSelectedId(item.id); setMessage({ text: "", type: "info" }); }}>
                <small>#{item.id} · {item.escalation_id ? item.status === "Reviewed" ? "Reviewed" : "Nurse escalation" : "Urgent alert"}</small>
                <strong>{item.patient_name || item.full_name || "Unnamed case"}</strong>
                <span>{item.risk_level} · {formatRiskPercent(item.risk_probability)} · Age {formatNumber(item.age)}</span>
              </button>
            ))}
          </div>
          <div className="wf-review">
            <div className="wf-head">
              <h2>Selected Case Details</h2>
              <button id="viewExplainabilityBtn" className="wf-btn" disabled={!selectedCase || saving} onClick={openExplainability}>View Explainability Insights</button>
            </div>
        <div id="doctorCaseDetails" className="doctor-case-details">
          {!selectedCase ? (
            <div className="scope-item">Select a case from urgent alerts or nurse escalations.</div>
          ) : (
            <>
              <div className="case-detail-grid">
                <div className="case-detail-card"><h4>Prediction ID</h4><p>#{selectedCase.id}</p></div>
                <div className="case-detail-card"><h4>Patient</h4><p>{selectedCase.patient_name || selectedCase.full_name || `Patient #${selectedCase.id}`}</p></div>
                <div className="case-detail-card"><h4>Risk Level</h4><p>{selectedCase.risk_level}</p></div>
                <div className="case-detail-card"><h4>Risk Probability</h4><p>{formatRiskPercent(selectedCase.risk_probability)}</p></div>
                <div className="case-detail-card"><h4>Age</h4><p>{formatNumber(selectedCase.age)}</p></div>
                <div className="case-detail-card"><h4>Resting BP</h4><p>{formatNumber(selectedCase.trestbps)} mmHg</p></div>
                <div className="case-detail-card"><h4>Status</h4><p>{selectedCase.status || "Pending"}</p></div>
                <div className="case-detail-card"><h4>Decision</h4><p>{selectedCase.doctor_decision || "Not recorded"}</p></div>
              </div>
              <div className="doctor-note-box"><strong>Triage Message:</strong> {buildDoctorAlertMessage(selectedCase)}</div>
              {selectedCase.doctor_note ? <div className="doctor-note-box secondary-note"><strong>Doctor Note:</strong> {selectedCase.doctor_note}</div> : null}
              <div className="doctor-note-box secondary-note">
                <strong>Logged:</strong> {formatDateTime(selectedCase.created_at)}
                {selectedCase.model_version ? ` · model ${selectedCase.model_version}` : " · legacy model output"}
              </div>
            </>
          )}
        </div>
        {selectedCase?.escalation_id && selectedCase.status !== "Reviewed" ? (
          <div id="doctorDecisionPanel" className="doctor-decision-panel">
            <h3>Triage Decision</h3>
            <p>Select a disposition, then save your review for case #{selectedCase.id}.</p>
            <div className="decision-grid">
              {DECISIONS.map(([value, label]) => (
                <button key={value} className="mini-btn decision-btn" type="button" disabled={saving} aria-pressed={draft.decision === value} onClick={() => updateDraft({ decision: value })}>
                  {label}
                </button>
              ))}
            </div>
            <label className="decision-note-label" htmlFor="doctorDecisionNote">Review note</label>
            <textarea id="doctorDecisionNote" className="decision-note" rows={3} disabled={saving} maxLength={500} placeholder="Optional review note" value={draft.note} onChange={(event) => updateDraft({ note: event.target.value })} />
            <div className="wf-head"><small>{draft.note.length} / 500 characters</small>
              <button id="saveDecision" className="wf-btn wf-primary" disabled={!draft.decision || saving} onClick={() => saveDecision(draft.decision)}>
                {saving ? "Saving…" : "Save decision"}
              </button>
            </div>
          </div>
        ) : selectedCase && !key ? <small>Decisions can be recorded after nurse escalation.</small> : null}
          </div>
        </div>}
      </section>

      <ExplainabilityModal open={modal.open} loading={modal.loading} data={modal.data} onClose={() => { modalRequest.current++; setModal({ open: false, loading: false, data: null }); }} />
      {user?.role === "Admin" ? <p className="hint">Viewing as administrator.</p> : null}
    </DashboardShell>
  );
}

