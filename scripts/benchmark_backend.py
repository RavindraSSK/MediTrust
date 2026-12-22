"""Run against one checkout at a time with an isolated, synthetic SQLite DB."""

import argparse
import json
import os
import resource
import statistics
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter


def run(repo, output):
    with tempfile.TemporaryDirectory(prefix="meditrust-benchmark-") as directory:
        os.environ.update(
            DATABASE_URL=f"sqlite:///{directory}/bench.db",
            ADMIN_EMAIL="benchmark@example.com",
            ADMIN_PASSWORD="Synthetic@2026",
            JWT_SECRET="benchmark-only-not-for-production",
            APP_ENV="test",
            GEMINI_API_KEY="",
            RAG_USE_LLM="false",
            RAG_EMBEDDING_MODEL="",
            MODEL_S3_URI="",
            LOG_LEVEL="WARNING",
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
            NUMBA_NUM_THREADS="1",
            NUMEXPR_NUM_THREADS="1",
        )
        sys.path.insert(0, str(repo.resolve() / "backend"))
        import numpy as np
        from fastapi.testclient import TestClient
        from sqlalchemy import event, insert, select

        from app.db import SessionLocal, engine
        from app.main import app
        from app.models import PredictionLog, User

        started = perf_counter()
        with TestClient(app) as client:
            startup = perf_counter() - started
            ready = client.get("/health/ready")
            assert ready.status_code == 200, ready.text
            login = client.post("/auth/login", json={"email": "benchmark@example.com", "password": "Synthetic@2026"})
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            with SessionLocal.begin() as db:
                owner = db.scalar(select(User.id).where(User.email == "benchmark@example.com"))
                db.execute(
                    insert(PredictionLog),
                    [
                        dict(
                            first_name=f"Benchmark{i % 25:02d}",
                            last_name="Sample",
                            full_name=f"Benchmark{i % 25:02d} Sample",
                            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                            created_by_user_id=owner,
                            risk_level=("High", "Medium", "Low")[i % 3],
                            risk_probability=(0.8, 0.5, 0.1)[i % 3],
                            clinical_context=json.dumps({"synthetic": "x" * 8192}),
                            explanation_summary="Synthetic benchmark record",
                        )
                        for i in range(3000)
                    ],
                )
            results = {
                "synthetic_assessments": 3000,
                "startup_seconds": round(startup, 3),
                "endpoints": {},
            }
            counts = {"orm_rows": 0, "sql_statements": 0}

            def on_load(_row, _context):
                counts["orm_rows"] += 1

            def on_sql(*_args):
                counts["sql_statements"] += 1

            event.listen(PredictionLog, "load", on_load)
            event.listen(engine, "before_cursor_execute", on_sql)
            try:
                for name, method, path, body in [
                    ("recent", "GET", "/patients/recent", None),
                    ("search", "POST", "/patients/search", {"q": "Benchmark"}),
                    ("summary", "GET", "/dashboard/summary", None),
                ]:
                    durations = []
                    for i in range(8):
                        counts.update(orm_rows=0, sql_statements=0)
                        t = perf_counter()
                        response = client.request(method, path, headers=headers, json=body)
                        elapsed = (perf_counter() - t) * 1000
                        assert response.status_code == 200, response.text
                        if i:
                            durations.append(elapsed)
                    data = response.json()
                    results["endpoints"][name] = {
                        **counts,
                        "p50_ms": round(statistics.median(durations), 3),
                        "max_ms": round(max(durations), 3),
                        "response_bytes": len(response.content),
                        "result": [row["id"] for row in data] if isinstance(data, list) else data,
                    }
            finally:
                event.remove(PredictionLog, "load", on_load)
                event.remove(engine, "before_cursor_execute", on_sql)
            # Exercise unchanged real inference with template RAG (no external requests).
            sample = dict(
                first_name="Benchmark",
                last_name="Inference",
                age=58,
                sex=1,
                cp=4,
                trestbps=156,
                chol=286,
                fbs=1,
                restecg=1,
                thalach=118,
                exang=1,
                oldpeak=2.8,
                slope=2,
                ca=2,
                thal=7,
            )
            durations = []
            for i in range(3):
                # Match the existing demo export: the permutation explainer is
                # stochastic. Seed the isolated test before each explanation,
                # after warm-up, so both versions use the same permutation draws.
                np.random.seed(42)
                t = perf_counter()
                response = client.post("/predict", headers=headers, json=sample)
                assert response.status_code == 200, response.text
                if i:
                    durations.append((perf_counter() - t) * 1000)
            result = response.json()
            results["prediction"] = {
                "p50_ms": round(statistics.median(durations), 3),
                "risk_probability": result["risk_probability"],
                "risk_level": result["risk_level"],
                "base_value": result["base_value"],
                "impacts": {factor["feature"]: factor["impact"] for factor in result["all_features"]},
            }
            results["process_peak_rss_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)
        output.write_text(json.dumps(results, indent=2) + "\n")
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.repo, args.output)
