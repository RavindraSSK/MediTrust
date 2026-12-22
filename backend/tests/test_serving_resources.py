"""Serving limits must preserve the reference SHAP background and per-case explanations."""

import runpy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import sleep
from types import SimpleNamespace

import numpy as np
import pandas as pd
from conftest import DEMO_PATIENT, HEALTHY_PATIENT

from app.ml_service import FEATURE_ORDER, ModelService

GUNICORN = Path(__file__).resolve().parents[1] / "gunicorn.conf.py"


def test_worker_and_bind_defaults(monkeypatch):
    for key in ("GUNICORN_BIND", "GUNICORN_WORKERS", "PORT"):
        monkeypatch.delenv(key, raising=False)
    config = runpy.run_path(str(GUNICORN))
    assert config["workers"] == 1 and config["bind"] == "0.0.0.0:8000"
    monkeypatch.setenv("PORT", "8080")
    assert runpy.run_path(str(GUNICORN))["bind"] == "0.0.0.0:8080"
    monkeypatch.setenv("GUNICORN_BIND", "127.0.0.1:8081")
    monkeypatch.setenv("GUNICORN_WORKERS", "3")
    config = runpy.run_path(str(GUNICORN))
    assert config["workers"] == 3 and config["bind"] == "127.0.0.1:8081"


def test_background_preserves_sample_and_column_order(tmp_path):
    path = tmp_path / "background.csv"
    frame = pd.DataFrame({name: range(175) for name in reversed(FEATURE_ORDER)})
    frame["irrelevant"] = "excluded"
    frame.to_csv(path, index=False)
    expected = frame[FEATURE_ORDER].sample(n=100, random_state=42)
    pd.testing.assert_frame_equal(ModelService(background_path=path)._load_background(), expected)


def test_shared_explainer_is_serialized(monkeypatch):
    service = ModelService()
    start = Barrier(2)
    active = False

    def explainer(matrix):
        nonlocal active
        assert not active, "Concurrent reuse of the same SHAP masker"
        active = True
        try:
            sleep(0.025)  # Release the GIL while the masker is busy.
            return SimpleNamespace(values=matrix / 1000, base_values=[0.1])
        finally:
            active = False

    loaded = SimpleNamespace(
        preprocessor=SimpleNamespace(transform=lambda frame: frame.to_numpy()),
        explainer=explainer,
        feature_names=FEATURE_ORDER,
    )
    monkeypatch.setattr(service, "ensure_loaded", lambda: loaded)

    def explain(case):
        start.wait(timeout=5)
        _, factors, _, _ = service.explain(case, "High")
        return next(factor["impact"] for factor in factors if factor["feature"] == "age")

    cases = (DEMO_PATIENT, HEALTHY_PATIENT)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(explain, cases))
    np.testing.assert_allclose(results, [case["age"] / 1000 for case in cases])
