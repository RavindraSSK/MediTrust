# Backend performance and deployment sizing (Step 6)

This changes resource handling, not the trained model, feature encoding, thresholds, SHAP sample, evidence corpus, or clinical access rules.

## Query bounds

- Recent/search returns at most 5 (configurable up to 20)/20 distinct name groups. Rank visible records in SQL, then load only the selected rows.
- GET and POST history endpoints return up to 50 rows by default (1–100 allowed), in descending assessment ID order. Send the last displayed ID as `before_id` to continue. This represents insertion order rather than an editable clinical timestamp. The React client loads 21 and displays 20 to detect additional records.
- Dashboard counts use conditional aggregates. Large evidence and explanation fields are deferred on list endpoints, and only escalations for the displayed page are loaded.
- SQLite/PostgreSQL migrations create six indexes idempotently. Index creation on a large established database can lock writes. Back up and schedule the migration before production rollout.
- Name-based grouping is legacy behavior, not a unique patient identifier. Verify identity before care decisions. A future schema migration should introduce a stable patient ID.

## Small-instance configuration

| Setting | Default | Purpose |
| --- | --- | --- |
| GUNICORN_WORKERS | 1 | Avoid replicating model and explainer per worker |
| PORT | 8000 | HTTP listen port (unless GUNICORN_BIND is set) |
| DB_POOL_SIZE | 2 | PostgreSQL connections per process |
| DB_MAX_OVERFLOW | 1 | Temporary connections per process |
| OMP_NUM_THREADS, OPENBLAS_NUM_THREADS, MKL_NUM_THREADS | 1 each in Docker | Limit native thread multiplication |
| NUMEXPR_NUM_THREADS, NUMBA_NUM_THREADS | 1 each in Docker | Limit native thread multiplication |

SHAP access is serialized per worker. This protects shared explainer state but can increase queueing under concurrency. Keep real inference and evidence retrieval enabled; do not replace them with fabricated results. Test actual container peak memory and p95 latency on the selected provider before promising capacity. The single-worker default does not guarantee that any given free-tier memory limit is sufficient. Optional embedding models or additional workers cost memory.

## Reproducible checks

CI compares two checkouts on the same runner and identical 3,000 synthetic assessments with 8 KiB contexts. It asserts response parity, reduced ORM materialization and no increase in SQL statement count; a synthetic real-model prediction asserts risk and SHAP parity with the same NumPy permutation seed (test only). Latency and process peak RSS are observations, not pass/fail timing thresholds. RSS is measured for one TestClient process, not a deployed container or multi-worker process, and cannot establish hosting capacity. All data are synthetic; no cloud account or paid model API is required.

Run locally in an installed environment:

```sh
python scripts/benchmark_backend.py --repo . --output after.json
pytest backend/tests -p no:cacheprovider
```

PostgreSQL provider URLs use the installed psycopg2 driver explicitly, including under SQLAlchemy 2.1. The PostgreSQL CI job uses its own disposable database and runs the backend test suite. Do not point the tests at a real clinical database. The browser test covers first page, failed older-page retry, successful append, and search reset at desktop and mobile widths.
