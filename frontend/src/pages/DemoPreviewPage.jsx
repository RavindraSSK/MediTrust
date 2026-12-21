import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { FEATURE_LABELS, formatFeatureValue } from "../lib/clinical.js";
import cases from "./demo-cases.json";
import "./demo.css";

const choices = [
  ["high", "01", "Full handoff"],
  ["medium", "02", "Second review"],
  ["low", "03", "Routine queue"],
];
const storageKey = "meditrust.replay." + cases.high.version;
const stages = ["Intake", "Assessment", "Escalated", "Doctor review", "Reviewed"];
const pct = n => (100 * n).toFixed(1) + "%";

function restore() {
  try {
    const data = JSON.parse(sessionStorage.getItem(storageKey));
    if (choices.some(([id]) => id === data?.id) && Number.isInteger(data.step)
      && data.step >= 0 && data.step <= (data.id === "low" ? 1 : 4)) return data;
  } catch { /* Storage is optional in private browsing. */ }
  return { id: "high", step: 0 };
}

function Factors({ item }) {
  const [expanded, setExpanded] = useState(false);
  const peak = Math.max(...item.factors.map(f => Math.abs(f.impact)), 0.001);
  return <section className="mt-card" data-testid="shap">
    <div className="mt-kicker">Model explanation · SHAP</div>
    <h2>What moved the score?</h2>
    <p>Each bar shows a change from the model baseline of {pct(item.baseline)} in percentage points. These are model contributions, not causes.</p>
    <div className="mt-legend"><span>← Decreases</span><span>Increases →</span></div>
    {item.factors.slice(0, expanded ? 13 : 5).map(({label, impact}) =>
      <div key={label} className="mt-factor">
        <span>{label}</span>
        <div className="mt-track"><i className={impact < 0 ? "minus" : "plus"}
          style={{width: Math.abs(impact) * 50 / peak + "%"}} /></div>
        <strong>{impact > 0 ? "+" : ""}{(impact * 100).toFixed(2)}</strong>
      </div>)}
    <button className="mt-text" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
      {expanded ? "Show top five" : "Show all 13 contributions"}</button>
  </section>;
}

function Evidence({ sources }) {
  const [index, setIndex] = useState(-1);
  const source = sources[index];
  return <section className="mt-card">
    <div className="mt-kicker">Evidence · Recorded retrieval</div>
    <h2>Explore the sources</h2>
    <p>These excerpts come from the project’s curated summaries. Retrieval does not change the model score.</p>
    {sources.map(({title}, i) => <div key={i}>
      <button className="mt-source" data-testid={i === 0 ? "citation" : undefined}
        aria-expanded={i === index} onClick={() => setIndex(i === index ? -1 : i)}>
        <b>S{i+1}</b><span>{title}</span><span>{i === index ? "−" : "+"}</span></button>
      {i === index && <div className="mt-excerpt" data-testid="passage">
        <blockquote>{source.passage}</blockquote>
        <a href={source.url} target="_blank" rel="noopener noreferrer">Open original source ↗</a>
      </div>}
    </div>)}
  </section>;
}

export default function DemoPreviewPage() {
  const location = useLocation();
  const navigate = useNavigate();
  useEffect(() => { window.scrollTo(0, 0); }, []);
  const scenario = new URLSearchParams(location.search).get("case");
  const [{id, step}, setState] = useState(() =>
    choices.some(([key]) => key === scenario) ? { id: scenario, step: 0 } : restore()
  );
  useEffect(() => {
    if (!scenario) return;
    // Consume the landing-page selection once so refresh resumes the walkthrough.
    try { sessionStorage.setItem(storageKey, JSON.stringify({ id, step })); } catch { /* Optional storage */ }
    navigate("/demo", { replace: true, state: null });
  }, [scenario, navigate, id, step]);
  const intake = useRef(null);
  const item = cases[id];
  const [, number, title] = choices.find(([key]) => key === id);
  const low = id === "low";
  const done = low ? step === 1 : step === 4;
  const role = step >= 3 ? "Doctor" : "Nurse";
  function move(next, selected = id) {
    const data = { id: selected, step: next };
    if (next === 0 && intake.current) intake.current.open = false;
    setState(data);
    try { sessionStorage.setItem(storageKey, JSON.stringify(data)); } catch { /* In-memory mode */ }
  }
  const actions = [
    ["start", "View recorded assessment"],
    ["escalate", "Escalate to doctor"],
    ["review", "Switch to doctor review"],
    ["finish", "Record review decision"],
  ];
  const notes = [
    "Check the 13 recorded inputs, then reveal the model result.",
    "Handoff note · Please review the model score, its leading factors and the source excerpts.",
    "The nurse’s note and recorded assessment are ready in the simulated doctor queue.",
    "Simulated decision · Acknowledge the assessment and return the case to the team for follow-up.",
    "The doctor acknowledged the assessment and returned the case to the team.",
  ];
  return <div className="mt-demo">
    <header><div className="mt-wrap mt-flex">
      <Link className="mt-logo" to={"/?case=" + id}><img width="34" height="34" src="/mark.svg" alt="" />MediTrust</Link>
      <div className="mt-flex"><a href="https://github.com/RavindraSSK/MediTrust" target="_blank" rel="noreferrer">GitHub ↗</a>
      <Link to="/login">Clinician sign in</Link></div>
    </div></header>
    <main className="mt-wrap">
      <div className="mt-intro">
        <div className="mt-kicker">Guided demo &nbsp; / &nbsp; Synthetic cases only</div>
        <h1>From assessment to review</h1>
        <p>Follow a case through the team’s workflow. All predictions and explanations are recorded examples for education only. No clinical use.</p>
      </div>
      <div role="group" aria-label="Choose a case to restart the walkthrough" className="mt-cases">
        {choices.map(([key, num, label]) => <button key={key} data-testid={"case-"+key} aria-pressed={key===id}
          onClick={() => { if (key !== id) move(0,key); }}>
          <b>{num}</b><span>{label}<small>Age {cases[key].inputs.age} · {key === "low" ? "2 steps" : "5 steps"}</small></span>
        </button>)}
      </div>
      <div className="mt-layout" key={id}>
        <div>
          <section className="mt-hero">
            <div className="mt-flex"><span className="mt-kicker">Case MT-{number} · {title}</span>
              <button data-testid="reset" onClick={() => move(0)}>↺ Replay</button></div>
            <div aria-live="polite">
              {step === 0 ? <h2>Review the intake</h2> : <><h2 data-testid="score">{pct(item.score)} <span>{item.band} band</span></h2>
                <p>Recorded model probability of coronary artery disease</p></>}
              <div className="mt-stats">{["age","trestbps","chol"].map((key,i) =>
                <div key={key}><small>{["Age","Resting BP","Cholesterol"][i]}</small>
                  <strong>{formatFeatureValue(key,item.inputs[key])}</strong></div>)}</div>
            </div>
            <details ref={intake}><summary>All 13 inputs</summary>
              <dl>{Object.entries(item.inputs).map(([key,v]) => <div key={key}>
                <dt>{FEATURE_LABELS[key]}</dt><dd>{formatFeatureValue(key,v)}</dd></div>)}</dl>
            </details>
          </section>
          {step > 0 && <><Factors item={item}/><Evidence sources={item.sources}/></>}
        </div>
        <aside className="mt-card">
          <div className="mt-kicker">Simulated role · {role}</div>
          <h2>Case timeline</h2>
          <ol>{(low ? ["Intake","Routine queue"] : stages).map((name,i) =>
            <li key={name} aria-current={step === i ? "step" : undefined} className={i<=step ? "active" : ""}>
              <b>{i<step || done ? "✓" : i+1}</b>{name}</li>)}</ol>
          <div aria-live="polite">
            {done && <strong data-testid="complete">Walkthrough complete</strong>}
            <p>{done && low ? "This example stays in the routine queue. Try case 01 for the doctor handoff." : notes[step]}</p>
          </div>
          {!done && <button className="mt-action" data-testid={actions[step][0]} onClick={event => { if (event.detail <= 1) move(step+1); }}>{actions[step][1]} →</button>}
          {done && <button className="mt-action" data-testid="next" onClick={event => { if (event.detail <= 1) move(0, choices[Number(number) % choices.length][0]); }}>Try next case →</button>}
          <small>Progress stays in this tab. Selecting another case starts a new walkthrough.</small>
        </aside>
      </div>
      <footer>Logistic regression · Model {item.version} · UCI Cleveland dataset · Recorded replay</footer>
    </main>
  </div>;
}
