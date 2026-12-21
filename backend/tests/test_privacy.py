"""Regression checks for session isolation, clinical authorization and browser caching."""

from uuid import uuid4

import pytest
from conftest import DEMO_PATIENT, _create_approved_user, auth_header, login

PASSWORD = "Synthetic@2026"


@pytest.fixture
def fresh_doctor(client, admin_token):
    email = f"privacy-{uuid4().hex}@example.com"
    token = _create_approved_user(client, admin_token, email, PASSWORD, "Doctor")
    return email, token


@pytest.mark.parametrize(
    "path",
    [
        "/predictions/recent",
        "/predictions/urgent",
        "/dashboard/summary",
        "/cases/triage-queue",
        "/cases/999999/explainability",
        "/patients/search?q=Demo",
        "/patients/records?first_name=Demo&last_name=Patient",
        "/doctor/escalations",
        "/admin/cases",
        "/admin/audit-log",
    ],
)
def test_signed_out_requests_never_return_records(client, path):
    assert client.get(path).status_code == 401


def test_clinical_roles_are_checked_before_case_lookup(client, nurse_token, doctor_token):
    nurse = auth_header(nurse_token)
    doctor = auth_header(doctor_token)
    assert client.get("/doctor/escalations", headers=nurse).status_code == 403
    assert client.post("/cases/999999/escalate", headers=doctor).status_code == 403
    decision = {"decision": "Immediate physician review", "note": "Synthetic case"}
    response = client.post("/doctor/escalations/999999/decision", headers=nurse, json=decision)
    assert response.status_code == 403
    for headers in (nurse, doctor):
        assert client.get("/admin/cases", headers=headers).status_code == 403
        assert client.get("/admin/audit-log", headers=headers).status_code == 403


@pytest.mark.parametrize("role", ["Admin", "Patient"])
def test_public_signup_refuses_non_clinician_roles(client, admin_token, role):
    email = f"signup-{uuid4().hex}@example.com"
    body = {"email": email, "password": PASSWORD, "first_name": "Test", "last_name": "User", "role": role}
    response = client.post("/auth/register", json=body)
    assert response.json()["ok"] is False
    users = client.get("/admin/users", headers=auth_header(admin_token))
    assert users.status_code == 200
    assert all(user["email"] != email for user in users.json())


@pytest.mark.parametrize("path", ["/auth/me", "/predict", "/patients/recent"])
@pytest.mark.parametrize("signed_in", [False, True])
def test_private_responses_are_not_cached(client, nurse_token, path, signed_in):
    headers = auth_header(nurse_token) if signed_in else {}
    if path == "/predict":
        response = client.post(path, json=DEMO_PATIENT, headers=headers)
    else:
        response = client.get(path, headers=headers)
    assert response.status_code == (200 if signed_in else 401)
    directives = {item.strip().lower() for item in response.headers.get("cache-control", "").split(",")}
    assert "no-store" in directives


def test_role_change_requires_fresh_login(client, admin_token, fresh_doctor):
    email, token = fresh_doctor
    original = auth_header(token)
    assert client.get("/doctor/escalations", headers=original).status_code == 200
    users = client.get("/admin/users", headers=auth_header(admin_token)).json()
    uid = next(user["id"] for user in users if user["email"] == email)
    changed = client.patch(f"/admin/users/{uid}/role", json={"role": "Nurse"}, headers=auth_header(admin_token))
    assert changed.status_code == 200
    assert client.get("/auth/me", headers=original).status_code == 401
    assert client.get("/doctor/escalations", headers=original).status_code == 401
    refreshed = auth_header(login(client, email, PASSWORD)["access_token"])
    assert client.get("/auth/me", headers=refreshed).json()["role"] == "Nurse"
    assert client.get("/doctor/escalations", headers=refreshed).status_code == 403


def test_logout_revokes_only_the_current_session(client, fresh_doctor):
    email, first = fresh_doctor
    second = login(client, email, PASSWORD)["access_token"]
    assert first != second
    for token in (first, second):
        assert client.get("/auth/me", headers=auth_header(token)).status_code == 200
    assert client.post("/auth/logout", headers=auth_header(first)).status_code == 200
    for path in ("/auth/me", "/patients/recent"):
        assert client.get(path, headers=auth_header(first)).status_code == 401
        assert client.get(path, headers=auth_header(second)).status_code == 200


def test_assignment_controls_lists_and_details(client, admin_token, nurse_token, fresh_doctor):
    _, token = fresh_doctor
    doctor, nurse, admin = map(auth_header, (token, nurse_token, admin_token))
    nurse_id = client.get("/auth/me", headers=nurse).json()["id"]
    doctor_id = client.get("/auth/me", headers=doctor).json()["id"]
    case = client.post(
        "/predict", headers=nurse, json=dict(DEMO_PATIENT, first_name="Scoped", last_name="Fixture")
    ).json()
    cid = case["case_id"]
    url = "/admin/doctor-nurse-assignments"

    def check(visible):
        for path in (
            "/predictions/recent",
            "/predictions/urgent",
            "/cases/triage-queue",
            "/patients/recent",
            "/patients/search?q=Scoped",
            "/patients/records?first_name=Scoped&last_name=Fixture",
        ):
            result = client.get(path, headers=doctor)
            assert result.status_code == 200
            assert ("Scoped" in result.text) == visible, path
        for path, body in [
            ("/patients/search", {"q": "Scoped"}),
            ("/patients/records", {"first_name": "Scoped", "last_name": "Fixture"}),
        ]:
            result = client.post(path, json=body, headers=doctor)
            assert result.status_code == 200 and ("Scoped" in result.text) == visible
        assert client.get(f"/cases/{cid}/explainability", headers=doctor).status_code == (200 if visible else 404)
        assert (client.get("/dashboard/summary", headers=doctor).json()["total_predictions"] > 0) == visible

    check(False)
    assignment = client.post(url, headers=admin, json={"doctor_id": doctor_id, "nurse_id": nurse_id}).json()[
        "assignment"
    ]
    check(True)
    assert client.delete(url + "/" + str(assignment["id"]), headers=admin).status_code == 200
    check(False)


def test_reset_revokes_sessions_and_proof_is_account_bound(client, fresh_doctor, monkeypatch):
    from app.routers import auth

    email, token = fresh_doctor
    sent = []
    monkeypatch.setattr(auth, "send_reset_code_email", lambda address, code: sent.append(code))
    client.post("/auth/request-reset", json={"email": email})
    proof = client.post("/auth/verify-reset-code", json={"email": email, "code": sent[0]}).json()["reset_token"]
    payload = {"email": email, "new_password": "Renewed!2030", "reset_token": proof}
    assert not client.post("/auth/reset-password", json=dict(payload, email="admin@example.com")).json()["ok"]
    assert client.post("/auth/reset-password", json=payload).json()["ok"]
    assert client.get("/auth/me", headers=auth_header(token)).status_code == 401
    assert login(client, email, "Renewed!2030")["ok"]


def test_request_id_is_bounded_and_excludes_email(client):
    for value in ("synthetic@example.com", "a" * 65):
        response = client.get("/health", headers={"X-Request-ID": value})
        assert response.headers["X-Request-ID"] != value
