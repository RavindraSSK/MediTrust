"""Generate public, synthetic replays using the committed model and local RAG corpus."""

import ast
import json
import math
import os
import sys
from itertools import combinations
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
OUTPUT = ROOT / "frontend/src/pages/demo-cases.json"
VERSION = "20260909-065200"


def fixtures(fields):
    # Reading literals avoids importing the test client, app, database or user records.
    tree = ast.parse((BACKEND / "tests/conftest.py").read_text(encoding="utf-8"))
    cases = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in {"DEMO_PATIENT", "HEALTHY_PATIENT"}:
                raw = ast.literal_eval(node.value)
                cases[name] = {key: raw[key] for key in fields}
    return cases["DEMO_PATIENT"], cases["HEALTHY_PATIENT"]


def find_medium(low, high, score, classify):
    # Swap whole feature values so categorical inputs always retain valid codes.
    for count in range(1, len(low)):
        for keys in combinations(low, count):
            candidate = low | {key: high[key] for key in keys}
            if classify(score(candidate))[0] == "Medium":
                return candidate
    raise ValueError("No synthetic medium-band case found")


def sources(citations):
    result = []
    for item in citations:
        url = item["url"].strip()
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None:
            continue
        if item["title"].strip() and item["excerpt"].strip():
            result.append({"title": item["title"], "url": url, "passage": item["excerpt"]})
    if not result:
        raise ValueError("No retrieved passages with HTTPS references")
    return result


def main():
    # Settings are resolved at import time. Override inherited deployment configuration.
    os.environ.update(
        MODEL_DIR=str(ROOT / "ml/models"),
        BACKGROUND_DATA_PATH=str(ROOT / "ml/data/processed/heart_disease_clean.csv"),
        RAG_CORPUS_DIR=str(BACKEND / "app/rag/corpus"),
        MODEL_S3_URI="", GEMINI_API_KEY="", RAG_USE_LLM="false", RAG_EMBEDDING_MODEL="",
        RAG_TOP_K="6", RISK_RULE_IN="0", RISK_RULE_OUT="0", JWT_SECRET="offline-export-only",
    )
    sys.path.insert(0, str(BACKEND))
    import numpy as np

    from app.clinical_encoding import FEATURE_ORDER
    from app.ml_service import model_service
    from app.rag import get_clinical_context_service
    from app.risk import risk_level_from_probability as classify

    loaded = model_service.ensure_loaded()
    if loaded.version != VERSION or loaded.explainer is None:
        raise ValueError("Unexpected model version or unavailable SHAP explainer")
    rag = get_clinical_context_service()
    high, low = fixtures(FEATURE_ORDER)
    medium = find_medium(low, high, model_service.predict_probability, classify)
    cases = {}
    for key, inputs in (("high", high), ("medium", medium), ("low", low)):
        if len(inputs) != 13 or any(type(v) not in (int, float) for v in inputs.values()):
            raise ValueError("Unexpected synthetic input fields")
        score = model_service.predict_probability(inputs)
        band, message = classify(score)
        if band.lower() != key or not 0 <= score <= 1:
            raise ValueError(f"Unexpected prediction for {key}")
        # PermutationExplainer initialization can reseed NumPy. Pin the draws per case after loading.
        np.random.seed(42)
        top, features, baseline, _ = model_service.explain(inputs, band)
        if len(features) != 13 or {f["feature"] for f in features} != set(inputs):
            raise ValueError(f"Incomplete SHAP explanation for {key}")
        if not math.isclose(baseline + sum(f["impact"] for f in features), score, abs_tol=1e-6):
            raise ValueError(f"SHAP contributions do not reproduce the {key} score")
        context = rag.build(inputs, score, band, message, top)
        cases[key] = {
            "inputs": inputs, "score": score, "band": band, "version": loaded.version,
            "baseline": baseline,
            "factors": [{"label": f["label"], "impact": f["impact"]}
                        for f in sorted(features, key=lambda f: abs(f["impact"]), reverse=True)],
            "sources": sources(context["citations"]),
        }
    OUTPUT.write_text(json.dumps(cases, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
