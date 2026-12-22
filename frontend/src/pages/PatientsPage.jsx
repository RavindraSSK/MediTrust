import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { fetchPatientRecords, fetchRecentPatients, searchPatients } from "../api/endpoints.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { useBodyClass } from "../hooks/useBodyClass.js";
import { formatDateTime, formatRiskPercent } from "../lib/format.js";

const PAGE_SIZE = 20;

function PatientDetail({ records, state, hasMore, onLoadOlder }) {
  if (state === "loading") return <div className="patient-detail-empty" role="status">Loading patient record...</div>;
  if (state === "error") return <div className="patient-detail-empty" role="alert">Unable to load the history. Select the patient again to retry.</div>;
  if (!records) return <div className="patient-detail-empty">Select a patient record to view saved assessment data.</div>;
  if (!records.length) return <div className="patient-detail-empty">No risk assessment data found for this patient.</div>;

  const latest = records[0];
  return (
    <>
      <div className="patient-detail-header">
        <div>
          <h3>{latest.full_name || "Patient Record"}</h3>
          <p>Latest saved cardiovascular risk assessment data.</p>
        </div>
        <div className={`patient-risk-chip ${String(latest.risk_level || "").toLowerCase()}`}>{latest.risk_level || "Unknown"}</div>
      </div>
      <div className="patient-detail-grid">
        <div className="patient-detail-card">
          <small>Risk Probability</small>
          <strong>{formatRiskPercent(latest.risk_probability)}</strong>
        </div>
        <div className="patient-detail-card">
          <small>Triage Recommendation</small>
          <strong>{latest.triage_message || "N/A"}</strong>
        </div>
        <div className="patient-detail-card">
          <small>Age</small>
          <strong>{latest.age ?? "N/A"}</strong>
        </div>
        <div className="patient-detail-card">
          <small>Saved On</small>
          <strong>{formatDateTime(latest.created_at)}</strong>
        </div>
      </div>
      <div className="patient-metric-grid">
        <div className="field-card"><label>Resting Blood Pressure</label><div className="patient-metric-value">{latest.trestbps ?? "N/A"} mmHg</div></div>
        <div className="field-card"><label>Cholesterol</label><div className="patient-metric-value">{latest.chol ?? "N/A"} mg/dL</div></div>
        <div className="field-card"><label>Max Heart Rate</label><div className="patient-metric-value">{latest.thalach ?? "N/A"}</div></div>
        <div className="field-card"><label>ST Depression</label><div className="patient-metric-value">{latest.oldpeak ?? "N/A"}</div></div>
        <div className="field-card"><label>Chest Pain Type</label><div className="patient-metric-value">{latest.cp ?? "N/A"}</div></div>
        <div className="field-card"><label>Vessel Count</label><div className="patient-metric-value">{latest.ca ?? "N/A"}</div></div>
      </div>
      <div className="patient-history-box">
        <h4>Assessment history</h4>
        <p role="status" className="section-subtitle">
          {records.length} {records.length === 1 ? "assessment" : "assessments"} shown · Newest first
          {state === "appending" ? " · Loading older assessments…" : !hasMore ? " · End of history" : ""}
        </p>
        <div className="history-list">
          {records.map((record) => (
            <div className="history-item" key={record.id}>
              <strong>{formatDateTime(record.created_at)}</strong>
              <span>
                {record.risk_level} risk • {formatRiskPercent(record.risk_probability)}
                {record.legacy_model ? <span className="legacy-chip">legacy model</span> : null}
              </span>
            </div>
          ))}
        </div>
        {state === "appendError" && <p role="alert">Unable to load older assessments. Your current results are still available.</p>}
        {hasMore && (
          <button type="button" className="btn-secondary" disabled={state === "appending"} onClick={onLoadOlder}>
            {state === "appending" ? "Loading…" : state === "appendError" ? "Retry older assessments" : "Load older"}
          </button>
        )}
      </div>
    </>
  );
}

export default function PatientsPage() {
  useBodyClass("assessment-page");
  const { user, displayName, dashboardPath, logout } = useAuth();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [patients, setPatients] = useState([]);
  const [listState, setListState] = useState("loading");
  const [listMessage, setListMessage] = useState("");
  const [records, setRecords] = useState(null);
  const [recordState, setRecordState] = useState("idle");
  const [selected, setSelected] = useState(null);

  const [hasMore, setHasMore] = useState(false);
  const [searching, setSearching] = useState(false);
  const listRequest = useRef(null);
  const historyRequest = useRef(null);

  const cancelRequests = useCallback(() => {
    listRequest.current?.abort();
    historyRequest.current?.abort();
  }, []);

  const selectPatient = useCallback(async (patient, beforeId) => {
    historyRequest.current?.abort();
    const request = new AbortController();
    historyRequest.current = request;
    const { signal } = request;
    const append = beforeId != null;
    if (!append) {
      setSelected(patient);
      setRecords(null);
      setHasMore(false);
    }
    setRecordState(append ? "appending" : "loading");
    try {
      // Fetch one extra record only to determine whether another page exists.
      const rows = await fetchPatientRecords(patient.first_name || "", patient.last_name || "", {
        limit: PAGE_SIZE + 1, beforeId, signal,
      });
      if (signal.aborted) return;
      if (!Array.isArray(rows) || rows.some((row, index) =>
        !Number.isInteger(row.id) || (index ? row.id >= rows[index - 1].id : append && row.id >= beforeId)
      )) throw new Error("Unexpected history page");
      const page = rows.slice(0, PAGE_SIZE);
      setRecords((current) => append ? [...current, ...page] : page);
      setHasMore(rows.length > PAGE_SIZE);
      setRecordState("ready");
    } catch {
      if (!signal.aborted) setRecordState(append ? "appendError" : "error");
    }
  }, []);

  const loadList = useCallback(
    async (searchTerm) => {
      cancelRequests();
      const request = new AbortController();
      listRequest.current = request;
      const { signal } = request;
      setPatients([]);
      setSelected(null);
      setRecords(null);
      setHasMore(false);
      setRecordState("idle");
      setSearching(Boolean(searchTerm));
      setListState("loading");
      setListMessage(searchTerm ? "Searching patients..." : "");
      try {
        const items = searchTerm ? await searchPatients(searchTerm, signal) : await fetchRecentPatients(5, signal);
        if (signal.aborted) return;
        if (!Array.isArray(items)) throw new Error("Unexpected patient list");
        setPatients(items);
        setListState("ready");
        if (items.length) selectPatient(items[0]);
      } catch {
        if (signal.aborted) return;
        setListState("error");
        setListMessage(searchTerm ? "Search failed. Please try again." : "Unable to load recent patients.");
      }
    },
    [cancelRequests, selectPatient]
  );

  useEffect(() => {
    loadList("");
    return cancelRequests;
  }, [loadList, cancelRequests, user?.id]);

  const runSearch = () => loadList(query.trim());

  return (
    <div className="wrapper">
      <div className="card">
        <div className="topbar">
          <div>
            <h1>MediTrust</h1>
            <div className="subtitle">Review recent patients, search prior records, and inspect previous cardiovascular risk assessments.</div>
            <div className="session-strip">
              <span id="currentUserRole" className="session-pill">{user?.role || "Clinician"}</span>
              <span id="currentUserName" className="session-user">{displayName || "Signed in user"}</span>
            </div>
            <div className="actions nav-links">
              <Link to="/assessment" className="btn-secondary result-link-btn">New Assessment</Link>
              <Link to={dashboardPath} className="btn-secondary result-link-btn">Dashboard</Link>
              <button id="logoutBtn" className="btn-secondary" type="button" onClick={() => { cancelRequests(); logout(); navigate("/login", { replace: true }); }}>Logout</button>
            </div>
          </div>
          <div className="pill">Patient Records</div>
        </div>

        <div className="quick-overview">
          <div className="overview-card">
            <small>Records View</small>
            <strong>Open one of the five most recent patients or search by patient name to review prior risk assessment results.</strong>
          </div>
        </div>

        <div className="section-box">
          <div className="section-header">
            <div>
              <div className="section-title">Search Patients</div>
              <div className="section-subtitle">Search by first name, last name, or full patient name.</div>
            </div>
          </div>
          <div className="patient-search-row">
            <input id="patientSearchInput" aria-label="Search patient name" maxLength={161} type="text" placeholder="Search patient name" value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); runSearch(); } }} />
            <button id="patientSearchBtn" className="btn-secondary" type="button" onClick={runSearch}>Search</button>
          </div>
        </div>

        <div className="patient-layout">
          <div className="section-box patient-list-box">
            <div className="section-header">
              <div>
                <div className="section-title">{searching ? "Search results" : "Recent Patients"}</div>
                <div className="section-subtitle">{searching ? "Patients whose names match your search." : "The five latest patients with saved risk assessment records."}</div>
              </div>
            </div>
            <div id="patientList" className="patient-list" aria-live="polite">
              {listState === "loading" ? <div className="patient-empty-state">{listMessage || "Loading patients..."}</div> : null}
              {listState === "error" ? <div className="patient-empty-state">{listMessage}</div> : null}
              {listState === "ready" && !patients.length ? <div className="patient-empty-state">{searching ? "No matching names. Try another search." : "No patient records found yet."}</div> : null}
              {listState === "ready"
                ? patients.map((item) => (
                    <button
                      type="button"
                      className={`patient-item${selected === item ? " is-selected" : ""}`}
                      key={item.id}
                      aria-pressed={selected === item}
                      onClick={() => selectPatient(item)}
                    >
                      <div className="patient-item-head">
                        <strong>{item.full_name || "Unknown patient"}</strong>
                        <span className={`patient-risk-chip ${String(item.risk_level || "").toLowerCase()}`}>{item.risk_level || "Unknown"}</span>
                      </div>
                      <div className="patient-item-meta">
                        <span>Risk {formatRiskPercent(item.risk_probability)}</span>
                        <span>Age {item.age ?? "N/A"}</span>
                        <span>{formatDateTime(item.created_at)}</span>
                      </div>
                    </button>
                  ))
                : null}
            </div>
          </div>

          <div className="section-box patient-detail-box">
            <div className="section-header">
              <div>
                <div className="section-title">Patient Risk Assessment Data</div>
                <div className="section-subtitle">History groups records by first and last name. Different people can share a name.</div>
              </div>
            </div>
            <div id="patientDetail">
              <PatientDetail
                records={records}
                state={recordState}
                hasMore={hasMore}
                onLoadOlder={() => selectPatient(selected, records.at(-1).id)}
              />
            </div>
          </div>
        </div>

        <div className="footer">
          <div>© 2026 MediTrust</div>
          <div>Historical patient record review</div>
        </div>
      </div>
    </div>
  );
}
