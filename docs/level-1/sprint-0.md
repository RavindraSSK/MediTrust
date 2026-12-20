# MediTrust Level 1 | Sprint 0

**Decision for review.** Deliver one complete synthetic case on the web before adding live inference to the public demo. Preserve the authenticated clinician workflow. Defer mobile UI to Level 2 and reuse the case contract. This is an educational portfolio demo, with no real patient information or clinical use.

## Baseline at 185990f

| Area | Evidence | Implication |
| --- | --- | --- |
| Public entry | [DemoPreviewPage](../../frontend/src/pages/DemoPreviewPage.jsx) contains age 67 and a literal 78%. Open Assessment links to /assessment?demo=true. [App](../../frontend/src/App.jsx) protects that route and [RequireAuth](../../frontend/src/auth/AuthContext.jsx) redirects a signed-out visitor to /. | A visitor leaves the demo. The protected form uses age 58 from [DEMO_PATIENT](../../frontend/src/lib/clinical.js). Do not reuse 78% for that case. |
| Clinical features | [Prediction routes](../../backend/app/routers/predictions.py) cover assessment, patient history, triage, escalation and doctor review. | Reuse these workflows behind authentication. A simulated role switch must never grant permissions. |
| Model | [Model card](../../ml/models/model_metadata.json) records LogisticRegression version 20260909-065200. [Risk mapping](../../backend/app/risk.py) assigns Medium at the lower cutoff and High at the upper cutoff. | For this card, Low is below 0.12, Medium is 0.12 to below 0.45 and High starts at 0.45. Classify before rounding. Record the effective thresholds when producing examples. |
| Evidence | [RAG service](../../backend/app/rag/service.py) supports retrieval, optional generation, checks and template fallback. | Show the score separately from SHAP contributions and retrieved sources. Label the narrative mode. Hide unsupported claims. |
| Build | [Main CI 17](https://github.com/RavindraSSK/MediTrust/actions/runs/34911024249) passed backend, frontend, retraining and Docker jobs. [Deploy 22](https://github.com/RavindraSSK/MediTrust/actions/runs/34911024360) skipped EC2 deployment and S3 upload. | Historical checks establish a build baseline only. No public release verified. |

## Test evidence and gaps

Five isolated tests ran against the shipped JSON and actual risk function. Sensitivity at the lower cutoff is 103/108 (95.37%, target 95%). Specificity at the upper cutoff is 110/128 (85.94%, target 85%). These are stored out-of-fold results, not external clinical validation. The tests also check label direction, cutoff order and six boundary values. Raising either target to 100% in memory caused the corresponding check to fail as expected.

Run the focused checks from the repository root with backend dependencies installed.

~~~sh
PYTHONPATH=backend python3 -m unittest discover -s backend/tests -p 'test_model_card_contract.py' -v
~~~

This checks card consistency without inference. It does not validate the model binary, retrain the model or test runtime environment overrides. The separate retraining job in [CI](../../.github/workflows/ci.yml) currently enforces sensitivity at 90% and omits specificity. Apply both card targets after retraining in a follow-up change.

**Still open for MT-01 and MT-03.** Repeat the full suite and production frontend build on a complete checkout. Record the commit, test counts and failures. In a fresh browser context, choose Explore Demo and Open Assessment. Capture the redirect and an independent direct visit to /assessment?demo=true. Keep the direct route protected after the fix. The redirect above was traced in source, not observed in a running browser.

## Sprint 1 handoff

| Order | Owner | Output and acceptance |
| --- | --- | --- |
| MT-02 | Product and design | Specify desktop and phone views with case ID, role, status, next action and keyboard focus. Include empty, loading, evidence unavailable, error and reset states. |
| MT-03 | Independent QA | Write a failing browser test first. From /demo reach a score, explanation, cited passage, escalation and review without sign-in. No private requests, shared credentials or writes. |
| MT-04 | API | Extract scoring, explanation and retrieval from persistence. Keep auth and writes in the clinical route. Prove existing responses remain compatible. |
| MT-05 | ML | Start with one synthetic high case. Export the 13 coded inputs, model version, cutoffs, unrounded score, SHAP baseline and factors, exact excerpts, source links and narrative mode. Compare against the Python service. Expand to three bands before release. |
| MT-06–07 | React | Replace the preview in place. Clearly label recorded examples. Keep one case through simulated nurse escalation and doctor review. Store only synthetic session progress. Reload resumes, replay resets, double-clicks never duplicate events. |
| MT-08 | QA and lead | Two isolated sessions, keyboard and phone checks, no login redirect in demo, protected routes still protected. Target four of five first-time testers finishing within 90 seconds. Include screenshots and test logs. |

## Release conditions

- Verify anonymous, unrelated-user and role access with synthetic records. Test PostgreSQL startup, migrations, restart and persistence separately from SQLite tests.
- Preserve the original model version and explanation when reviewing old cases. Clearly distinguish any recomputation. Missing Gemini credentials or retrieval timeouts must leave the score unchanged.
- For live inference, measure cold start, peak resident memory and p95 over 50 warm requests including SHAP. Compare one and two workers. Require actual feature contributions, no restarts or failed requests, and 25% memory headroom on the candidate host. A readiness response alone is insufficient.
- Keep hosting undecided until measurements. Review [PR 86](https://github.com/RavindraSSK/MediTrust/pull/86) separately. Keep existing portfolio deployments untouched. Test a preview with a direct /demo refresh, expected build ID, model version and rollback before requesting publication.

## Working agreement

The lead scopes one ticket per branch and records dependencies. The implementer provides code and tests. An independent reviewer checks the diff and QA reproduces the journey. Return failures with expected and observed behavior. The product owner decides on public release and spending. No agent signs off its own implementation. Follow [repository guidance](../../AGENTS.md). Keep secrets, private records and credentials out of tickets and screenshots.
