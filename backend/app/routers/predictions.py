"""Risk prediction, explainability, triage workflow and patient records."""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import case, func, select, true
from sqlalchemy.orm import Session, defer

from .. import models
from ..config import settings
from ..db import get_db
from ..ml_service import model_service
from ..models import User
from ..observability import PREDICTION_LATENCY, PREDICTIONS_TOTAL
from ..rag import get_clinical_context_service
from ..risk import get_thresholds, normalize_risk_level, risk_level_from_probability
from ..schemas import PredictRequest, PredictResponse, TriageDecisionIn
from ..security import ROLE_ADMIN, ROLE_DOCTOR, ROLE_NURSE, require_clinical_user, require_roles
from ..serializers import (
    build_fallback_explanation,
    compose_full_name,
    feature_to_clinical_text,
    load_clinical_context,
    patient_display_name,
    serialize_prediction_log,
    serialize_triage_case,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Prediction"])

VALID_TRIAGE_DECISIONS = {"Immediate physician review", "Priority monitoring", "Routine follow-up"}
CLINICAL_FEATURES = [
    "age",
    "sex",
    "cp",
    "trestbps",
    "chol",
    "fbs",
    "restecg",
    "thalach",
    "exang",
    "oldpeak",
    "slope",
    "ca",
    "thal",
]


def _checked_summary(context: dict | None) -> str | None:
    """Reuse only the checked narrative. Never call a second, ungrounded writer."""
    if (
        context
        and context.get("mode") == "llm"
        and (context.get("quality") or {}).get("verification") == "structural"
        and (context.get("guardrails") or {}).get("passed")
    ):
        return context.get("narrative")
    return None


def _build_clinical_context(payload, prob, level, msg, top_features) -> dict | None:
    if not settings.rag_enabled:
        return None
    try:
        return get_clinical_context_service().build(payload, prob, level, msg, top_features)
    except Exception:  # noqa: BLE001 - RAG must never break predictions
        logger.warning("Clinical context unavailable")
        return None


def visible_cases(user: User):
    """Only admins, the author and their currently assigned care team."""
    if user.role == ROLE_ADMIN:
        return true()
    assignment = models.DoctorNurseAssignment
    if user.role == ROLE_DOCTOR:
        actor, teammate, role = assignment.doctor_id, assignment.nurse_id, ROLE_NURSE
    else:
        actor, teammate, role = assignment.nurse_id, assignment.doctor_id, ROLE_DOCTOR
    partners = (
        select(teammate)
        .join(User, User.id == teammate)
        .where(actor == user.id, User.role == role, User.role_status == "approved")
    )
    owner = models.PredictionLog.created_by_user_id
    return (owner == user.id) | owner.in_(partners)


def prediction_list(db: Session):
    return db.query(models.PredictionLog).options(
        defer(models.PredictionLog.clinical_context), defer(models.PredictionLog.explanation_summary)
    )


def get_case_or_404(case_id: int, db: Session, user: User) -> models.PredictionLog:
    case = db.query(models.PredictionLog).filter(visible_cases(user)).filter(models.PredictionLog.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found.")
    return case


@router.post("/predict", response_model=PredictResponse)
def predict(
    req: PredictRequest,
    user: User = Depends(require_clinical_user),
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    raw = req.model_dump()
    first_name = raw.pop("first_name").strip()
    last_name = raw.pop("last_name").strip()
    payload = model_service.validate(raw)

    prob = model_service.predict_probability(payload)
    level, msg = risk_level_from_probability(prob)
    top_features, all_features, base_value, explanation_summary = model_service.explain(payload, level)

    clinical_context = _build_clinical_context(payload, prob, level, msg, top_features)
    gemini_summary = _checked_summary(clinical_context)

    log = models.PredictionLog(
        full_name=compose_full_name(first_name, last_name),
        first_name=first_name,
        last_name=last_name,
        **payload,
        risk_probability=prob,
        risk_level=level,
        model_version=model_service.model_version,
        created_by_user_id=user.id,
        explanation_summary=explanation_summary,
        clinical_context=json.dumps(clinical_context) if clinical_context else None,
    )
    db.add(log)
    db.flush()
    models.audit(db, "Prediction", user.id, log.id)
    db.commit()
    db.refresh(log)

    PREDICTIONS_TOTAL.labels(level).inc()
    PREDICTION_LATENCY.observe(time.perf_counter() - started)
    rule_out, rule_in = get_thresholds()
    return PredictResponse(
        case_id=log.id,
        risk_probability=prob,
        risk_level=level,
        triage_recommendation=msg,
        thresholds={"rule_out": rule_out, "rule_in": rule_in},
        explanation_summary=explanation_summary,
        gemini_summary=gemini_summary,
        top_features=top_features,
        all_features=all_features,
        base_value=base_value,
        model_version=model_service.model_version,
        model_name=model_service.info().get("model_name"),
        clinical_context=clinical_context,
        generated_at=datetime.now(UTC).isoformat(),
    )


@router.get("/predictions/recent")
def recent_predictions(limit: int = 10, user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 100))
    rows = prediction_list(db).filter(visible_cases(user)).order_by(models.PredictionLog.id.desc()).limit(limit).all()
    return [serialize_prediction_log(r) for r in rows]


@router.get("/predictions/urgent")
def urgent_predictions(limit: int = 10, user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 100))
    rows = (
        prediction_list(db)
        .filter(visible_cases(user))
        .filter(models.PredictionLog.risk_level == "High")
        .order_by(models.PredictionLog.id.desc())
        .limit(limit)
        .all()
    )
    return [serialize_prediction_log(r) for r in rows]


@router.get("/dashboard/summary", tags=["Dashboard"])
def dashboard_summary(user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    predictions = models.PredictionLog
    total, urgent, medium, low = (
        db.query(
            func.count(predictions.id),
            func.count(case((predictions.risk_level == "High", 1))),
            func.count(case((predictions.risk_level == "Medium", 1))),
            func.count(case((predictions.risk_level == "Low", 1))),
        )
        .filter(visible_cases(user))
        .one()
    )
    escalation = models.CaseEscalation
    opened, reviewed = (
        db.query(
            func.count(case((escalation.status == "Escalated", 1))),
            func.count(case((escalation.status == "Reviewed", 1))),
        )
        .join(predictions)
        .filter(visible_cases(user))
        .one()
    )
    total_users = pending = None
    if user.role == ROLE_ADMIN:
        total_users, pending = db.query(func.count(User.id), func.count(case((User.role_status == "pending", 1)))).one()
    return {
        "total_predictions": total,
        "urgent_cases": urgent,
        "medium_cases": medium,
        "low_cases": low,
        "total_users": total_users,
        "pending_users": pending,
        "open_escalations": opened,
        "reviewed_escalations": reviewed,
        "model_version": model_service.model_version,
    }


# ------------------------------------------------------------------- triage
@router.get("/cases/triage-queue", tags=["Cases"])
def triage_queue(user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    rows = (
        prediction_list(db)
        .filter(visible_cases(user))
        .order_by(models.PredictionLog.created_at.desc(), models.PredictionLog.id.desc())
        .limit(100)
        .all()
    )
    escalations = {
        item.case_id: item
        for item in db.query(models.CaseEscalation)
        .filter(models.CaseEscalation.case_id.in_([row.id for row in rows]))
        .all()
    }
    return [serialize_triage_case(row, escalations.get(row.id)) for row in rows]


@router.post("/cases/{case_id}/escalate", tags=["Cases"])
def escalate_case(
    case_id: int,
    user: User = Depends(require_roles(ROLE_NURSE, ROLE_ADMIN)),
    db: Session = Depends(get_db),
):
    case = get_case_or_404(case_id, db, user)
    if normalize_risk_level(case.risk_level) not in {"High", "Medium"}:
        raise HTTPException(status_code=400, detail="Only high-risk or selected medium-risk cases can be escalated.")

    existing = db.query(models.CaseEscalation).filter(models.CaseEscalation.case_id == case.id).first()
    if existing:
        return {
            "ok": False,
            "message": "This case is already escalated.",
            "case": serialize_triage_case(case, existing),
        }

    escalation = models.CaseEscalation(case_id=case.id, nurse_id=user.id)
    db.add(escalation)
    models.audit(db, "Escalation", user.id, case.id)
    db.commit()
    db.refresh(escalation)
    logger.info("Case %s escalated by %s", case.id, user.id, extra={"event": "escalate", "user": user.id})
    return {
        "ok": True,
        "message": "Case escalated to doctor for review.",
        "case": serialize_triage_case(case, escalation),
    }


@router.get("/doctor/escalations", tags=["Doctor"])
def doctor_escalations(user: User = Depends(require_roles(ROLE_DOCTOR, ROLE_ADMIN)), db: Session = Depends(get_db)):
    rows = (
        db.query(models.CaseEscalation, models.PredictionLog)
        .options(defer(models.PredictionLog.clinical_context), defer(models.PredictionLog.explanation_summary))
        .join(models.PredictionLog, models.CaseEscalation.case_id == models.PredictionLog.id)
        .filter(visible_cases(user))
        .order_by(models.CaseEscalation.created_at.desc(), models.CaseEscalation.id.desc())
        .all()
    )
    return [serialize_triage_case(case, escalation) for escalation, case in rows]


@router.post("/doctor/escalations/{escalation_id}/decision", tags=["Doctor"])
def doctor_triage_decision(
    escalation_id: int,
    data: TriageDecisionIn,
    user: User = Depends(require_roles(ROLE_DOCTOR, ROLE_ADMIN)),
    db: Session = Depends(get_db),
):
    decision = (data.decision or "").strip()
    if decision not in VALID_TRIAGE_DECISIONS:
        raise HTTPException(status_code=400, detail="Unsupported triage decision.")

    row = (
        db.query(models.CaseEscalation, models.PredictionLog)
        .join(models.PredictionLog, models.CaseEscalation.case_id == models.PredictionLog.id)
        .filter(visible_cases(user))
        .filter(models.CaseEscalation.id == escalation_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Escalation not found.")

    escalation, case = row
    updated = (
        db.query(models.CaseEscalation)
        .filter_by(id=escalation_id, status="Escalated")
        .update(
            {
                "status": "Reviewed",
                "doctor_id": user.id,
                "doctor_decision": decision,
                "doctor_note": (data.note or "").strip()[:500] or None,
                "reviewed_at": datetime.now(UTC),
            },
            synchronize_session=False,
        )
    )
    if not updated:
        raise HTTPException(status_code=409, detail="This escalation has already been reviewed.")
    models.audit(db, "Review", user.id, case.id)
    db.commit()
    db.refresh(escalation)
    return {"ok": True, "message": "Doctor triage decision saved.", "case": serialize_triage_case(case, escalation)}


@router.get("/cases/{case_id}/explainability", tags=["Cases"])
def case_explainability(case_id: int, user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    case = get_case_or_404(case_id, db, user)
    payload = {feature: getattr(case, feature) for feature in CLINICAL_FEATURES}
    if any(value is None for value in payload.values()):
        raise HTTPException(status_code=400, detail="This case is missing model inputs needed for explainability.")

    try:
        payload = model_service.validate(payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"This case was recorded with an encoding the current model does not accept: {exc}",
        ) from exc

    risk_level = normalize_risk_level(case.risk_level)
    triage_recommendation = risk_level_from_probability(float(case.risk_probability or 0))[1]
    top_features, all_features, base_value, explanation_summary = model_service.explain(payload, risk_level)

    clinical_context = load_clinical_context(case)
    if clinical_context is None:
        clinical_context = _build_clinical_context(
            payload, float(case.risk_probability or 0), risk_level, triage_recommendation, top_features
        )

    gemini_summary = _checked_summary(clinical_context)
    increasing = [feature_to_clinical_text(i) for i in top_features if i.get("direction") == "increases risk"]
    reducing = [feature_to_clinical_text(i) for i in top_features if i.get("direction") == "decreases risk"]
    clinical_summary = gemini_summary or build_fallback_explanation(top_features, risk_level)

    return {
        "case": serialize_prediction_log(case),
        "patient": {"id": case.id, "name": patient_display_name(case), "age": case.age},
        "risk_probability": case.risk_probability,
        "risk_level": risk_level,
        "triage_recommendation": triage_recommendation,
        "legacy_model": case.model_version is None,
        "model_version": case.model_version,
        "current_model_version": model_service.model_version,
        "risk_increasing_factors": increasing,
        "risk_reducing_factors": reducing,
        "clinical_interpretation": clinical_summary,
        "suggested_next_action": (
            "Arrange immediate physician review and correlate with symptoms, ECG, vitals, and troponin pathway."
            if risk_level == "High"
            else "Continue priority monitoring and escalate if symptoms, ECG, or vitals worsen."
            if risk_level == "Medium"
            else "Continue routine clinical review and patient education based on clinician judgment."
        ),
        "confidence_note": "AI model suggests this risk level, but final decision must be made by clinician.",
        "gemini_summary": gemini_summary,
        "fallback_summary": None if gemini_summary else clinical_summary,
        "explanation_summary": explanation_summary,
        "top_features": [feature_to_clinical_text(i) for i in top_features],
        "all_features": all_features,
        "base_value": base_value,
        "clinical_context": clinical_context,
    }


# ----------------------------------------------------------------- patients
def _latest_patients(db: Session, user: User, limit: int, search: str = ""):
    """Rank only the visible IDs; hydrate at most one record per name group."""
    p = models.PredictionLog
    order = (p.created_at.desc().nulls_last(), p.id.desc())
    ranks = db.query(
        p.id.label("case_id"),
        p.created_at.label("created_at"),
        func.row_number()
        .over(
            partition_by=(func.coalesce(p.first_name, ""), func.coalesce(p.last_name, ""), p.full_name),
            order_by=order,
        )
        .label("rn"),
    ).filter(visible_cases(user), p.full_name.isnot(None), p.full_name != "")
    if search:
        ranks = ranks.filter(p.full_name.ilike(f"%{search}%"))
    ranked = ranks.subquery()
    selected = (
        select(ranked.c.case_id)
        .where(ranked.c.rn == 1)
        .order_by(ranked.c.created_at.desc().nulls_last(), ranked.c.case_id.desc())
        .limit(limit)
    )
    rows = prediction_list(db).filter(p.id.in_(selected)).order_by(*order).all()
    return [serialize_prediction_log(row) for row in rows]


@router.get("/patients/recent", tags=["Patients"])
def recent_patients(limit: int = 5, user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    return _latest_patients(db, user, max(1, min(limit, 20)))


@router.get("/patients/search", tags=["Patients"], deprecated=True)
def search_patients(q: str = "", user: User = Depends(require_clinical_user), db: Session = Depends(get_db)):
    query = q.strip()
    return _latest_patients(db, user, 20, query) if query else []


def _records_page(db: Session, user: User, first_name: str, last_name: str, limit: int, before_id: int | None):
    p = models.PredictionLog
    query = prediction_list(db).filter(
        visible_cases(user), p.first_name == first_name.strip(), p.last_name == last_name.strip()
    )
    if before_id is not None:
        query = query.filter(p.id < before_id)
    rows = query.order_by(p.id.desc()).limit(limit).all()
    return [serialize_prediction_log(row) for row in rows]


@router.get("/patients/records", tags=["Patients"], deprecated=True)
def patient_records(
    first_name: str,
    last_name: str,
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    user: User = Depends(require_clinical_user),
    db: Session = Depends(get_db),
):
    return _records_page(db, user, first_name, last_name, limit, before_id)


# Keep names out of URLs and proxy access logs in the current web client.
@router.post("/patients/search", tags=["Patients"])
def search_by_name(
    q: str = Body(embed=True, max_length=161),
    user: User = Depends(require_clinical_user),
    db: Session = Depends(get_db),
):
    return search_patients(q, user, db)


@router.post("/patients/records", tags=["Patients"])
def records_by_name(
    first_name: str = Body(max_length=80),
    last_name: str = Body(max_length=80),
    limit: int = Body(default=50, ge=1, le=100),
    before_id: int | None = Body(default=None, ge=1),
    user: User = Depends(require_clinical_user),
    db: Session = Depends(get_db),
):
    return _records_page(db, user, first_name, last_name, limit, before_id)
