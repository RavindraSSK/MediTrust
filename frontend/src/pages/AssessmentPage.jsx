import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { predictRisk } from "../api/endpoints.js";
import { useAuth } from "../auth/AuthContext.jsx";
import ClinicalContextPanel from "../components/ClinicalContextPanel.jsx";
import "./assessment-updates.css";
import RiskResultCard from "../components/RiskResultCard.jsx";
import { useBodyClass } from "../hooks/useBodyClass.js";
import { CLINICAL_FIELDS, DEMO_PATIENT, VALUE_LABELS, getFeatureLabel } from "../lib/clinical.js";
import { errorMessage, safeNumber } from "../lib/format.js";
import { openPrintableReport } from "../lib/report.js";

function initialForm(isDemo) {
  const values = { first_name: "", last_name: "", age: "" };
  for (const field of CLINICAL_FIELDS) {
    values[field.id] = "";
  }
  if (isDemo) {
    for (const [key, value] of Object.entries(DEMO_PATIENT)) {
      values[key] = String(value);
    }
  }
  return values;
}

function FactorReview({ result }) {
  const [filter, setFilter] = useState("All");
  const [selected, setSelected] = useState(null);
  const context = result.clinical_context;
  const factors = (result.all_features?.length ? result.all_features : result.top_features || [])
    .filter((item) => Number.isFinite(item.impact))
    .sort((a, b) => Math.abs(b.impact) - Math.abs(a.impact));
  const visible = factors.filter(({ impact }) => filter === "All" || (filter === "Higher" ? impact > 0 : impact < 0));
  const active = visible.find((item) => item.feature === selected) || visible[0];
  const evidence = context?.evidence?.find((item) => item.feature === active?.feature);
  const sources = (context?.citations || []).filter((source) => evidence?.citation_ids?.includes(source.id));
  const max = Math.max(1e-10, ...factors.map((item) => Math.abs(item.impact)));
  // The API can fall back to raw linear contributions. Only show probability
  // units when the full decomposition reconciles with the returned probability.
  const base = result.base_value;
  const probabilityScale = result.all_features?.length && Number.isFinite(base) && base >= 0 && base <= 1 &&
    Math.abs(factors.reduce((sum, item) => sum + item.impact, base) - result.risk_probability) < 0.0001;
  const rawValue = result.clinical_inputs[active?.feature];
  const value = VALUE_LABELS[active?.feature]?.[rawValue] ?? rawValue;
  const unit = { age: "years", chol: "mg/dL", trestbps: "mmHg", thalach: "bpm" }[active?.feature];
  return (
    <section className="section-box mt-factors" aria-label="Prediction details">
      <small>Case {result.case_id} · {result.model_name} · {result.model_version}</small>
      <h2>What moved the score?</h2>
      {factors.length ? (
        <>
          <p>{probabilityScale
            ? `SHAP contributions are shown in percentage points (pp) from a baseline of ${(base * 100).toFixed(1)}%.`
            : "Showing raw model contributions. A probability-scale SHAP breakdown is unavailable."}
            {" "}Select a factor to inspect the input and any linked evidence. These associations do not establish causation.
          </p>
          <div className="mt-controls" role="group" aria-label="Contribution direction">
            {["All", "Higher", "Lower"].map((label) => (
              <button key={label} type="button" aria-pressed={filter === label} onClick={() => setFilter(label)}>
                {label}
              </button>
            ))}
          </div>
          <div className="mt-review">
            <div>
              {visible.map(({ feature, impact }) => (
                <button key={feature} className="mt-factor" type="button" aria-pressed={feature === active?.feature}
                  onClick={() => setSelected(feature)}>
                  <span>{getFeatureLabel(feature)}</span>
                  <strong>{impact > 0 ? "+" : ""}{probabilityScale ? (100 * impact).toFixed(2) + " pp" : impact.toFixed(4)}</strong>
                  <span className="mt-axis" aria-hidden="true">
                    <span style={{
                      width: Math.abs(impact) / max * 50 + "%",
                      [impact < 0 ? "right" : "left"]: "50%",
                      background: impact < 0 ? "#057468" : "#bb4c32",
                    }} />
                  </span>
                </button>
              ))}
              {!active && <p role="status">No factors in this direction.</p>}
            </div>
            {active && (
              <aside className="mt-insight" aria-live="polite">
                <small>Selected input</small>
                <h3>{getFeatureLabel(active.feature)} · {value} {unit}</h3>
                <p>{active.impact === 0 ? "No change to the model score." : active.impact > 0
                  ? "This feature raised the model score." : "This feature lowered the model score."}</p>
                <strong>Retrieved evidence</strong>
                <p>{evidence?.summary || "No linked evidence was returned for this factor."}</p>
                {sources.map((source) => (
                  <details key={source.id}>
                    <summary>[{source.id}] {source.title}</summary>
                    <p>{source.excerpt || source.citation}</p>
                    {/^https?:\/\//i.test(source.url) && <a href={source.url} target="_blank" rel="noreferrer">Open original source ↗</a>}
                  </details>
                ))}
              </aside>
            )}
          </div>
        </>
      ) : <p>Feature contributions are unavailable for this case.</p>}
      {context ? (
        <details className="mt-full-context">
          <summary>Review the full evidence summary and sources ({context.citations?.length || 0})</summary>
          <ClinicalContextPanel context={context} />
        </details>
      ) : <p>Evidence retrieval is unavailable. The model score is unchanged.</p>}
    </section>
  );
}

export default function AssessmentPage() {
  useBodyClass("assessment-page");
  const { user, displayName, dashboardPath, logout } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const isDemo = params.get("demo") === "true";
  const [form, setForm] = useState(() => initialForm(isDemo));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);

  const resetForm = (demo) => {
    setForm(initialForm(demo));
    setResult(null);
    setError("");
  };
  const update = (key) => (event) => {
    const value = event.target.value;
    setForm((current) => ({ ...current, [key]: value }));
    setResult(null);
    setError("");
  };
  const filled = Object.values(form).filter((value) => value.trim()).length;

  const payload = useMemo(() => {
    const values = { first_name: form.first_name.trim(), last_name: form.last_name.trim(), age: safeNumber(form.age) };
    for (const field of CLINICAL_FIELDS) {
      values[field.id] = safeNumber(form[field.id]);
    }
    return values;
  }, [form]);

  const handlePredict = async (event) => {
    event.preventDefault();
    if (busy) return;
    setResult(null);
    setError("");
    if (!payload.first_name || !payload.last_name) {
      setError("Please enter the patient's first and last name.");
      return;
    }
    if (payload.age === null || payload.age < 1 || payload.age > 120) {
      setError("Please enter a valid age (1-120).");
      return;
    }
    for (const field of CLINICAL_FIELDS) {
      if (!Number.isFinite(payload[field.id])) {
        setError(`Please enter a valid number for ${field.label.toLowerCase()}.`);
        return;
      }
    }
    setBusy(true);
    try {
      const data = await predictRisk(payload);
      setResult({
        ...data,
        clinical_inputs: payload,
        patient_name: `${payload.first_name} ${payload.last_name}`.trim(),
        current_role: user?.role || "Clinician",
      });
      setTimeout(() => document.getElementById("result")?.scrollIntoView({ behavior: "auto", block: "start" }), 50);
    } catch (err) {
      setError(err?.status ? errorMessage(err) : errorMessage(err, "Unable to reach the MediTrust API."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="wrapper">
      <div className="card">
        <div className="topbar">
          <div>
            <h1>MediTrust</h1>
            <div className="subtitle">
              Clinician decision-support prototype for cardiovascular risk screening. For decision support only, not a
              replacement for clinical judgment.
            </div>
            <div className="session-strip">
              <span id="currentUserRole" className="session-pill">
                {user?.role || "Clinician"}
              </span>
              <span id="currentUserName" className="session-user">
                {displayName || "Signed in user"}
              </span>
            </div>
            <div className="actions nav-links">
              <Link to={dashboardPath} className="btn-secondary result-link-btn">
                Dashboard
              </Link>
              <Link to="/patients" className="btn-secondary result-link-btn">
                Patients
              </Link>
              <Link to="/model" className="btn-secondary result-link-btn">
                Model Card
              </Link>
              <button
                id="logoutBtn"
                className="btn-secondary"
                type="button"
                onClick={() => {
                  logout();
                  navigate("/login", { replace: true });
                }}
              >
                Logout
              </button>
            </div>
          </div>
          <div className="pill">Risk Assessment</div>
        </div>

        <form id="riskForm" onSubmit={handlePredict} aria-busy={busy}>
          <fieldset className="mt-intake" disabled={busy}>
            <legend>New assessment</legend>
            <div className="mt-controls">
              <button type="button" onClick={() => resetForm(true)}>Load sample case</button>
              <button type="button" onClick={() => resetForm(false)}>Clear form</button>
              <span>{filled} of {Object.keys(form).length} fields filled</span>
            </div>
            <p>Use fictional names and synthetic values only. Running an assessment saves a case in the case history.</p>
          <div className="section-box">
            <div className="section-header">
              <div>
                <div className="section-title">Patient Information</div>
                <div className="section-subtitle">Enter the patient's basic profile before clinical assessment.</div>
              </div>
            </div>
            <div className="row">
              <div>
                <label htmlFor="patientFirstName">
                  Patient first name <span className="required-star">*</span>
                </label>
                <input required id="patientFirstName" placeholder="e.g., Ravi" autoComplete="off" value={form.first_name} onChange={update("first_name")} />
                <span className="hint">Use a fictional name.</span>
              </div>
              <div>
                <label htmlFor="patientLastName">
                  Patient last name <span className="required-star">*</span>
                </label>
                <input required id="patientLastName" placeholder="e.g., Kumar" autoComplete="off" value={form.last_name} onChange={update("last_name")} />
                <span className="hint">Use a fictional name.</span>
              </div>
              <div>
                <label htmlFor="age">
                  Age <span className="required-star">*</span>
                </label>
                <input required id="age" type="number" min="1" max="120" placeholder="e.g., 27" value={form.age} onChange={update("age")} />
                <span className="hint">Enter age in completed years.</span>
              </div>
            </div>
          </div>

          <div className="section-box">
            <div className="section-header">
              <div>
                <div className="section-title">Clinical Parameters</div>
                <div className="section-subtitle">Provide the core cardiac indicators used by the prediction model.</div>
              </div>
            </div>
            <div className="grid3">
              {CLINICAL_FIELDS.map((field) => (
                <div className="field-card" key={field.id}>
                  <label htmlFor={field.id}>
                    {field.label} <span className="required-star">*</span>
                  </label>
                  {field.type === "select" ? (
                    <select required id={field.id} value={form[field.id]} onChange={update(field.id)}>
                      <option value="" disabled>Choose an option</option>
                      {field.options.map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input required id={field.id} type="number" min={field.min} max={field.max} step={field.step || 1} value={form[field.id]} onChange={update(field.id)} />
                  )}
                  <span className="hint">{field.hint}</span>
                </div>
              ))}
            </div>
          </div>
          </fieldset>

          <button id="btn" className="btn" type="submit" disabled={busy}>
            {busy ? "Predicting..." : "Predict Risk"}
          </button>
        </form>

        {error ? (
          <div id="alert" className="alert" aria-live="polite" style={{ display: "block" }}>
            {error}
          </div>
        ) : null}

        {result ? (
          <>
            <RiskResultCard result={result} role={user?.role} dashboardPath={dashboardPath} onDownload={() => openPrintableReport(result, user)} />
            <FactorReview result={result} />
          </>
        ) : null}

        <div className="footer">
          <div>Copyright 2026 MediTrust</div>
          <div>AI-assisted screening prototype</div>
        </div>
      </div>
    </div>
  );
}

