import { useState } from "react";

import { formatRiskPercent } from "../lib/format.js";

const CITATION_RE = /(\[S\d+\])/g;

function Narrative({ text, citations, selected, select }) {
  const parts = String(text || "").split(CITATION_RE);
  return (
    <p className="context-narrative">
      {parts.map((part, index) => {
        const id = part.slice(1, -1);
        if (!/^\[S\d+\]$/.test(part) || !citations.some(item => item.id === id)) {
          return <span key={index}>{part}</span>;
        }
        return (
          <button type="button" className="cite" key={index} aria-label={`Inspect source ${id}`}
            style={{ border: "1px solid #96b6da", padding: "3px 7px", borderRadius: 6, cursor: "pointer" }}
            aria-pressed={selected === id} onClick={() => select(selected === id ? null : id)}>
            {part}
          </button>
        );
      })}
    </p>
  );
}

export default function ClinicalContextPanel({ context, compact = false }) {
  const [showSources, setShowSources] = useState(!compact);
  const [selected, select] = useState(null);
  if (!context) return null;

  const modelOutput = context.model_output || {};
  const citations = context.citations || [];
  const evidence = context.evidence || [];
  const source = citations.find(item => item.id === selected);
  const quality = context.quality;
  const modeLabel = context.mode === "llm" ? "Generated summary" : "Deterministic evidence template";

  return (
    <section className="context-panel" aria-label="Evidence-grounded clinical context">
      <div className="context-header">
        <div>
          <h3>Evidence-Grounded Clinical Context</h3>
          <p>Retrieved from curated guideline and literature summaries. Separate from the model score.</p>
        </div>
        <span className={`mode-badge ${context.mode === "llm" ? "llm" : "template"}`}>{modeLabel}</span>
      </div>

      {modelOutput.risk_level ? (
        <div className="model-output-echo">
          <span>
            Model output (read-only): <strong>{formatRiskPercent(modelOutput.risk_probability)}</strong> probability of coronary artery disease
          </span>
          <span>
            Band: <strong>{modelOutput.risk_level}</strong>
          </span>
          {modelOutput.triage_recommendation ? <span>{modelOutput.triage_recommendation}</span> : null}
        </div>
      ) : null}

      {quality && (
        <p className="context-disclaimer">
          {quality.linked_drivers} of {quality.drivers} queried factors linked to evidence · {quality.cited_sources} passages cited.
          {quality.missing_features?.length > 0 && " Some factors have no linked passage."}
        </p>
      )}
      {context.guardrails?.passed === false && (
        <p role="status">Generated text was unavailable or failed checks. Showing the evidence template.</p>
      )}
      <p className="context-disclaimer">
        {citations.length ? "Select a citation to inspect the retrieved passage. " : "No matching passages were retrieved. "}
        {context.mode === "llm" && "Citation checks do not establish that a passage supports every claim."}
      </p>
      <Narrative text={context.narrative} citations={citations} selected={selected} select={select} />
      {source && (
        <aside className="mt-passage" aria-live="polite"
          style={{ background: "#edf5ff", padding: 16, borderRadius: 12, overflowWrap: "anywhere", lineHeight: 1.6 }}>
          <strong>[{source.id}] {source.title}</strong>
          <p>{source.excerpt || "No excerpt stored for this record."}</p>
          {/^https?:\/\//i.test(source.url) && (
            <a href={source.url} target="_blank" rel="noreferrer" style={{ color: "#1658a1" }}>Open original source ↗</a>
          )}
        </aside>
      )}

      {evidence.length ? (
        <div className="evidence-grid">
          {evidence.map((item) => {
            const up = String(item.direction || "").includes("increase");
            const down = String(item.direction || "").includes("decrease");
            return (
              <article className="evidence-item" key={item.feature}>
                <strong>{item.value_text}</strong>
                <div className={`evidence-direction ${up ? "up" : down ? "down" : ""}`}>
                  {item.direction || "influences risk"} &middot; {item.citation_ids?.join(", ")}
                </div>
                <p>{item.summary}</p>
              </article>
            );
          })}
        </div>
      ) : null}

      {citations.length ? (
        <>
          <button type="button" className="citation-toggle" onClick={() => setShowSources((value) => !value)}>
            {showSources ? "Hide sources" : `Show ${citations.length} retrieved passages`}
          </button>
          {showSources ? (
            <ol className="citation-list" style={{ marginTop: 10 }}>
              {citations.map((citation) => (
                <li key={citation.id}>
                  <span className="citation-id">{citation.id}</span>
                  {/^https?:\/\//i.test(citation.url) ? (
                    <a href={citation.url} target="_blank" rel="noreferrer">
                      {citation.title}
                    </a>
                  ) : (
                    citation.title
                  )}
                  <span className="citation-source">
                    {citation.citation || citation.source}
                    {citation.evidence_type ? ` · ${citation.evidence_type}` : ""}
                  </span>
                </li>
              ))}
            </ol>
          ) : null}
        </>
      ) : null}

      <p className="context-disclaimer">{context.disclaimer}</p>
    </section>
  );
}
