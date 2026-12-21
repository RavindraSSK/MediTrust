"""Offline retrieval regression suite. Run pytest -q -s backend/tests/test_retrieval_quality.py.

One hand-labeled target document per query, no feature hints or LLM calls.
Rank is the first matching passage among three results, without deduplication.
These engineering checks do not assess clinical validity or generated answers.
"""

from pathlib import Path

from app.rag.corpus import load_corpus
from app.rag.retriever import HybridRetriever

CORPUS = Path(__file__).resolve().parents[1] / "app" / "rag" / "corpus"
PROBES = (
    ("Where does a systolic reading of 145 fall?", "acc-aha-2017-hypertension"),
    ("How are borderline total cholesterol levels classified?", "cholesterol-ncep-atp3-aha-acc-2018"),
    ("Which fasting glucose range indicates prediabetes?", "ada-standards-glucose-diabetes"),
    ("How is chest discomfort classified by symptoms?", "chest-pain-classification-2021"),
    ("What does LVH mean on a baseline ECG?", "resting-ecg-lvh-st-t"),
    ("How is heart rate recovery measured after exertion?", "maximum-heart-rate-chronotropic"),
    ("How does angina limit exercise capacity?", "exercise-angina-and-capacity"),
    ("What distinguishes a flat from a downsloping ST segment?", "st-segment-slope"),
    ("How does treadmill duration enter the Duke calculation?", "exercise-ecg-st-depression"),
    ("How is the extent of coronary disease counted on angiography?", "coronary-angiography-vessel-count"),
    ("How does a fixed perfusion defect appear at rest?", "myocardial-perfusion-imaging"),
    ("Which emergency department pathway uses serial troponin?", "ed-chest-pain-triage-heart-score"),
    ("Which prevention framework includes sleep and physical activity?", "aha-lifes-essential-8"),
    ("What is the target variable in the Cleveland dataset?", "uci-cleveland-heart-disease-dataset"),
    ("How does MediTrust explain its model predictions?", "meditrust-model-methods-limitations"),
    ("How do age and sex influence ASCVD estimates?", "age-sex-ascvd-risk"),
)


def test_retrieval_quality():
    documents = load_corpus(CORPUS)
    assert {target for _, target in PROBES} <= {doc.id for doc in documents}
    retriever = HybridRetriever.from_documents(documents)
    ranks = []
    for query, target in PROBES:
        ids = [result.passage.doc_id for result in retriever.search(query, top_k=3)]
        rank = ids.index(target) + 1 if target in ids else 0
        ranks.append(rank)
        rr = 1 / rank if rank else 0
        print(f"{query} | target={target} top3={ids} hit@1={int(rank == 1)} hit@3={int(bool(rank))} RR@3={rr:.3f}")

    count = len(ranks)
    hit1 = ranks.count(1) / count
    hit3 = sum(bool(rank) for rank in ranks) / count
    mrr = sum(1 / rank for rank in ranks if rank) / count
    print(f"n={count} hit@1={hit1:.4f} hit@3={hit3:.4f} MRR@3={mrr:.4f}")
    # Minimum engineering targets for this fixed probe set. Fail on any missed floor.
    assert hit1 >= 0.75
    assert hit3 >= 0.875
    assert mrr >= 0.80
