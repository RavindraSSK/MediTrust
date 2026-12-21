import { Link, Navigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext.jsx";
import cases from "./demo-cases.json";
import "./landing.css";

const options = ["high", "medium", "low"];
const repo = "https://github.com/RavindraSSK/MediTrust";
const percent = value => (value * 100).toFixed(1) + "%";

function Snapshot({ selected, select }) {
  const item = cases[selected];
  const top = item.factors.slice(0, 3);
  return (
    <section className="mt-snapshot" aria-label="Recorded model results">
      <div className="mh-between">
        <strong>Case preview</strong><span className="mh-recorded">Recorded output</span>
      </div>
      <div className="mh-switch" role="group" aria-label="Synthetic cases">
        {options.map((key, i) => (
          <button key={key} type="button" aria-pressed={key === selected}
            onClick={() => select(key)}>Case 0{i + 1}</button>
        ))}
      </div>
      <div aria-live="polite" aria-atomic="true">
        <div className="mh-readout">
          <div className="mh-ring" aria-hidden="true">
            <svg viewBox="0 0 120 120">
              <circle cx="60" cy="60" r="52" />
              <circle cx="60" cy="60" r="52" pathLength="100" strokeDasharray={item.score * 100 + " 100"} />
            </svg>
            <strong>{percent(item.score)}</strong>
          </div>
          <div>
            <span className="mh-minor">Model estimate</span>
            <h2><span className="mh-sr">{percent(item.score)} · </span>{item.band} risk band</h2>
            <p>Synthetic case · Age {item.inputs.age}</p>
          </div>
        </div>
        <div className="mh-between mh-labels"><strong>Top SHAP factors</strong><span>Percentage points</span></div>
        {top.map(({label, impact}) => (
          <div className="mh-line" key={label}>
            <span>{label}</span>
            <div aria-hidden="true"><i className={impact < 0 ? "mh-neg" : "mh-pos"}
              style={{width: Math.abs(impact) * 200 + "%"}} /></div>
            <b>{impact > 0 ? "+" : ""}{(impact * 100).toFixed(2)}</b>
          </div>
        ))}
        <p className="mh-caption">Baseline {percent(item.baseline)} · Showing 3 of 13 contributions</p>
      </div>
      <Link className="mh-open" to={"/demo?case=" + selected}>Open case 0{options.indexOf(selected)+1} →</Link>
    </section>
  );
}

export default function LandingPage() {
  const [params, setParams] = useSearchParams();
  const selected = options.includes(params.get("case")) ? params.get("case") : "high";
  const select = key => setParams({ case: key }, { replace: true, preventScrollReset: true });
  const { isAuthenticated, dashboardPath } = useAuth();
  if (isAuthenticated) return <Navigate to={dashboardPath} replace />;
  return (
    <div className="mt-home">
      <header className="mh-between mh-wrap">
        <div className="mh-wordmark"><img width="36" height="36" src="/mark.svg" alt="" />MediTrust</div>
        <nav aria-label="Main">
          <a href="#method">How it works</a>
          <a href={repo}>GitHub ↗</a>
          <Link className="mh-login" to="/login">Clinician sign in</Link>
        </nav>
      </header>
      <main>
        <div className="mh-hero">
          <div className="mh-grid mh-wrap">
            <div className="mh-copy">
              <p className="mh-eyebrow">Explainable AI for cardiology</p>
              <h1>What drives a<br/><em>cardiac risk score?</em></h1>
              <p className="mh-deck">Follow a synthetic case from nurse intake to doctor review. See how a model estimates coronary artery disease risk, what moved the score, and where the evidence comes from.</p>
              <div className="mh-actions">
                <Link to={"/demo?case=" + selected} className="mh-cta">Explore demo <span aria-hidden="true">→</span></Link>
                <span>Case 0{options.indexOf(selected)+1} · No login required</span>
              </div>
              <p className="mh-note">Educational simulation only. Not validated for clinical use.</p>
            </div>
            <Snapshot selected={selected} select={select} />
          </div>
        </div>
        <section className="mh-wrap mh-method" id="method">
          <p className="mh-eyebrow">How it works</p>
          <h2>Follow the assessment</h2>
          <ol>
            <li><strong>01</strong><h3>Review the inputs</h3><p>Inspect 13 recorded measurements and clinical codes. A logistic regression model trained on the UCI Cleveland dataset produced each estimate.</p></li>
            <li><strong>02</strong><h3>Explain the score</h3><p>Compare all 13 SHAP contributions with the model’s baseline. They describe the prediction, not the cause of disease.</p></li>
            <li><strong>03</strong><h3>Check the evidence</h3><p>Read retrieved passages alongside their sources. For cases 01 and 02, switch roles to complete a simulated handoff.</p></li>
          </ol>
          <details>
            <summary>Model details and limitations</summary>
            <p>Model {cases.high.version} was trained on a small historical cohort. These examples replay saved outputs and cannot assess a real person. The evidence panel uses hybrid retrieval over curated summaries. Retrieved text cannot change the score.</p>
            <a href={repo + "/blob/main/ml/models/model_metadata.json"}>Read the model card ↗</a>
          </details>
        </section>
      </main>
      <footer className="mh-between mh-wrap"><span>MediTrust · Educational project</span><a href={repo}>View on GitHub ↗</a></footer>
    </div>
  );
}
