# Checking MediTrust evidence

Use fictional cases only. The scoring model supplies the probability, band and recommendation. Retrieval and optional text generation cannot modify those fields.

## Inspect a case

1. In a disposable test environment, sign in and open Assessment. Choose Load sample case and run the assessment.
2. Compare the unrounded score with the two model cutoffs. Distance is measured in percentage points. It is a sensitivity indicator, not a confidence interval or calibration measure.
3. Select a feature to inspect its signed contribution. Probability-scale contributions plus the baseline should reproduce the score. Raw contributions use different units.
4. Expand the evidence summary and select a citation. Check the retrieved excerpt against the statement and follow the original source link. The excerpts are from project-authored summaries and may differ from the original publication.

## What the checks cover

- The service queries up to four leading features. A feature needs a matching metadata tag in the first two retrieved passages. Coverage counts only queried features. Two features can share one passage.
- A generated sentence needs a known reference and some terminology in common with each cited passage or title. Pattern checks reject some conflicting risk estimates, diagnosis claims and directives. This cannot verify entailment, negation or all numerical claims. Valid paraphrases can also fail.
- If the writer is disabled, unavailable or rejected, the service builds a deterministic summary using model fields and retrieved text. Without matching passages, it reports missing evidence. An unavailable retrieval service leaves the original score intact.
- Historical cases retain their stored context. Older records may lack coverage details.

## Reproduce

From the repository root with the backend development and ML dependencies installed, run these commands.

~~~sh
python -m pytest -q -s backend/tests/test_retrieval_quality.py
python -m pytest -q backend/tests/test_rag.py backend/tests/test_predict.py
~~~

The 16 fixed queries each have one expected document and no feature boosts. Hit@1 and hit@3 measure the share with the expected document among the first one or three passages. MRR@3 averages the reciprocal of the first matching rank, assigning zero to misses. The engineering floors are 0.75, 0.875 and 0.80 respectively. The queries were written for this corpus. They measure regression on familiar document topics, not clinical accuracy or generalization.

The Guided demo workflow starts a local Vite build and FastAPI against a temporary SQLite database. It checks a real browser prediction and source interaction, then submits a nurse escalation and doctor review over HTTP. The workflow disables external generation. Writer tests use controlled responses and a simulated timeout. Do not run the live test against an existing database.
