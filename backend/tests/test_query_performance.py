"""Guard patient-query bounds with synthetic rows and no inference or timing assumptions."""

from contextlib import contextmanager
from uuid import uuid4

import pytest
from conftest import DEMO_PATIENT, _create_approved_user, auth_header
from sqlalchemy import event

from app.db import SessionLocal
from app.models import DoctorNurseAssignment, PredictionLog

NAME = {"first_name": "Taylor", "last_name": "Querysample"}


@pytest.fixture(scope="module")
def history(client, admin_token):
    def account(role):
        token = _create_approved_user(client, admin_token, f"case-{uuid4().hex}@example.com", "Sample@2026", role)
        headers = auth_header(token)
        return headers, client.get("/auth/me", headers=headers).json()["id"]

    doctor, doctor_id = account("Doctor")
    _, nurse_id = account("Nurse")
    outsider, outsider_id = account("Nurse")

    def record(owner, first_name):
        fields = dict(DEMO_PATIENT, first_name=first_name, last_name=NAME["last_name"])
        return PredictionLog(
            **fields,
            full_name=f"{first_name} {NAME['last_name']}",
            created_by_user_id=owner,
            risk_probability=0.76,
            risk_level="High",
        )

    with SessionLocal.begin() as db:
        assignment = DoctorNurseAssignment(doctor_id=doctor_id, nurse_id=nurse_id)
        older = [record(doctor_id, f"Sample{i}") for i in range(24)]
        repeated = [record(nurse_id, NAME["first_name"]) for _ in range(123)]
        # Deduplication before authorization would hide all 123 visible rows.
        hidden = record(outsider_id, NAME["first_name"])
        db.add_all([assignment, *older, *repeated, hidden])
        db.flush()
        ids = [row.id for row in reversed(repeated)]
        unique = [ids[0], *(row.id for row in reversed(older))]
        hidden_id = hidden.id
        assignment_id = assignment.id

    try:
        yield doctor, ids, unique, outsider, hidden_id
    finally:
        with SessionLocal.begin() as db:
            db.query(PredictionLog).filter(PredictionLog.id.in_([*ids, *unique[1:], hidden_id])).delete()
            db.query(DoctorNurseAssignment).filter_by(id=assignment_id).delete()


@contextmanager
def bounded_loads(limit):
    """Count ORM objects constructed during one API call, including rows discarded in Python."""
    loaded = []

    def track(row, _context):
        loaded.append(row.id)

    event.listen(PredictionLog, "load", track)
    try:
        yield
    finally:
        event.remove(PredictionLog, "load", track)
    assert len(loaded) <= limit, f"Loaded {len(loaded)} prediction objects for a page of {limit}"


def row_ids(response):
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()]


def test_history_default_cursor_and_end(client, history):
    doctor, expected, _, _, _ = history
    body = NAME.copy()
    for start in range(0, len(expected), 50):
        with bounded_loads(50):
            page = row_ids(client.post("/patients/records", headers=doctor, json=body))
        assert page == expected[start : start + 50]
        body["before_id"] = page[-1]
    assert row_ids(client.post("/patients/records", headers=doctor, json=body)) == []


def test_history_custom_limit_and_team_scope(client, history):
    doctor, expected, _, outsider, hidden_id = history
    for limit in (1, 100):
        with bounded_loads(limit):
            response = client.post("/patients/records", headers=doctor, json=dict(NAME, limit=limit))
        assert row_ids(response) == expected[:limit]
    assert row_ids(client.post("/patients/records", headers=outsider, json=NAME)) == [hidden_id]
    assert row_ids(client.post("/patients/records", headers=outsider, json=dict(NAME, before_id=hidden_id))) == []


@pytest.mark.parametrize("limit", [0, 101])
def test_history_rejects_out_of_range_page_sizes(client, history, limit):
    response = client.post("/patients/records", headers=history[0], json=dict(NAME, limit=limit))
    assert response.status_code == 422


def test_recent_deduplicates_before_limiting(client, history):
    doctor, _, unique, outsider, hidden_id = history
    with bounded_loads(5):
        assert row_ids(client.get("/patients/recent", headers=doctor)) == unique[:5]
    assert row_ids(client.get("/patients/recent", headers=outsider)) == [hidden_id]


def test_search_deduplicates_before_limiting(client, history):
    doctor, _, unique, outsider, hidden_id = history
    body = {"q": "  qUeRySaMpLe  "}
    with bounded_loads(20):
        assert row_ids(client.post("/patients/search", headers=doctor, json=body)) == unique[:20]
    assert row_ids(client.post("/patients/search", headers=outsider, json=body)) == [hidden_id]


def test_index_migration_is_idempotent(client):
    from sqlalchemy import inspect

    from app.db import engine
    from app.migrations import INDEX_DDL, run_migrations

    for _ in range(2):
        run_migrations(engine)
    for statement in INDEX_DDL:
        name, table = statement.split()[5], statement.split()[7]
        assert name in {index["name"] for index in inspect(engine).get_indexes(table)}
