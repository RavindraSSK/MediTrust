from conftest import auth_header, login


def test_admin_is_seeded_and_gets_a_jwt(client):
    data = login(client, "admin@example.com", "TestAdmin@2026")
    assert data["ok"] and data["role"] == "Admin"
    assert data["access_token"] and data["token_type"] == "bearer"
    assert data["user"]["email"] == "admin@example.com"


def test_wrong_password_is_rejected(client):
    data = login(client, "admin@example.com", "nope-nope")
    assert data["ok"] is False and "access_token" not in data or data.get("access_token") is None


def test_me_requires_bearer_token(client, admin_token):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    me = client.get("/auth/me", headers=auth_header(admin_token)).json()
    assert me["email"] == "admin@example.com" and me["role"] == "Admin"


def test_new_signups_are_pending_until_admin_approves(client, admin_token):
    response = client.post(
        "/auth/register",
        json={
            "first_name": "Pending",
            "last_name": "Person",
            "email": "pending@example.com",
            "password": "Pending@2026",
            "role": "Nurse",
        },
    )
    assert response.json()["ok"] is True
    assert "approve" in response.json()["message"].lower()

    data = login(client, "pending@example.com", "Pending@2026")
    assert data["ok"] is False and "pending" in data["message"].lower()

    # Duplicate email is refused
    dup = client.post(
        "/auth/register",
        json={"first_name": "P", "last_name": "P", "email": "pending@example.com", "password": "Pending@2026"},
    ).json()
    assert dup["ok"] is False

    users = client.get("/admin/users", headers=auth_header(admin_token)).json()
    uid = next(u["id"] for u in users if u["email"] == "pending@example.com")
    rejected = client.patch(
        f"/admin/users/{uid}/role-status", json={"role_status": "rejected"}, headers=auth_header(admin_token)
    )
    assert rejected.status_code == 200
    assert "rejected" in login(client, "pending@example.com", "Pending@2026")["message"].lower()


def test_weak_password_is_rejected_at_registration(client):
    response = client.post(
        "/auth/register",
        json={"first_name": "A", "last_name": "B", "email": "weak@example.com", "password": "short", "role": "Doctor"},
    ).json()
    assert response["ok"] is False and "8" in response["message"]


def test_rbac_blocks_non_admins_from_admin_routes(client, doctor_token, nurse_token):
    assert client.get("/admin/users", headers=auth_header(doctor_token)).status_code == 403
    assert client.get("/admin/users", headers=auth_header(nurse_token)).status_code == 403
    assert client.get("/admin/users").status_code == 401


def test_universal_admin_cannot_be_demoted_or_deleted(client, admin_token):
    users = client.get("/admin/users", headers=auth_header(admin_token)).json()
    admin_id = next(u["id"] for u in users if u["email"] == "admin@example.com")
    assert client.delete(f"/admin/users/{admin_id}", headers=auth_header(admin_token)).status_code == 400
    assert (
        client.patch(
            f"/admin/users/{admin_id}/role", json={"role": "Nurse"}, headers=auth_header(admin_token)
        ).status_code
        == 400
    )


def test_change_password_uses_token_identity(client, admin_token):
    from conftest import _create_approved_user

    doctor_token = _create_approved_user(client, admin_token, "pwchange@example.com", "Doctor@2026", "Doctor")
    wrong = client.post(
        "/auth/change-password",
        json={"current_password": "wrong", "new_password": "Doctor@2027"},
        headers=auth_header(doctor_token),
    ).json()
    assert wrong["ok"] is False

    other = client.post(
        "/auth/change-password",
        json={"email": "admin@example.com", "current_password": "Doctor@2026", "new_password": "Doctor@2027"},
        headers=auth_header(doctor_token),
    ).json()
    assert other["ok"] is False and "signed-in" in other["message"]

    ok = client.post(
        "/auth/change-password",
        json={"current_password": "Doctor@2026", "new_password": "Doctor@2027"},
        headers=auth_header(doctor_token),
    ).json()
    assert ok["ok"] is True
    assert login(client, "pwchange@example.com", "Doctor@2027")["ok"] is True
    assert client.get("/auth/me", headers=auth_header(doctor_token)).status_code == 401


def test_login_rate_limit_returns_429_after_repeated_failures(client):
    client.post(
        "/auth/register",
        json={"first_name": "R", "last_name": "L", "email": "ratelimit@example.com", "password": "Limit@2026"},
    )
    statuses = []
    for _ in range(7):
        response = client.post("/auth/login", json={"email": "ratelimit@example.com", "password": "bad-password"})
        statuses.append(response.status_code)
    assert statuses[:5] == [200] * 5
    assert statuses[5] == 429
    assert "Retry-After" in response.headers


def test_password_reset_requires_one_time_proof(client, monkeypatch):
    from app.routers import auth

    email = "reset@example.com"
    captured = []
    monkeypatch.setattr(auth, "send_reset_code_email", lambda address, code: captured.append(code))
    client.post(
        "/auth/register",
        json={"first_name": "Re", "last_name": "Set", "email": email, "password": "Reset@2026"},
    )
    request = "/auth/request-reset"
    verify = "/auth/verify-reset-code"
    reset = "/auth/reset-password"
    reply = client.post(request, json={"email": email}).json()
    assert reply["ok"] and reply == client.post(request, json={"email": "missing@example.com"}).json()
    assert reply == client.post(request, json={"email": email}).json()
    assert len(captured) == 1
    proof = {"email": email, "code": captured[0]}
    response = client.post(verify, json=proof)
    assert response.headers["cache-control"] == "no-store"
    token = response.json()["reset_token"]
    assert token and not client.post(verify, json=proof).json()["ok"]
    payload = {"email": email, "new_password": "Reset@2027"}
    assert client.post(reset, json=payload).status_code == 422
    assert not client.post(reset, json={**payload, "reset_token": "x" * 43}).json()["ok"]
    payload["reset_token"] = token
    assert client.post(reset, json=payload).json()["ok"]
    assert not client.post(reset, json=payload).json()["ok"]


def test_password_reset_attempt_limit_and_expiry(client, monkeypatch):
    from app import otp_service
    from app.routers import auth

    captured = []
    monkeypatch.setattr(auth, "send_reset_code_email", lambda address, code: captured.append(code))
    email = "bounded@example.com"
    client.post(
        "/auth/register",
        json={"first_name": "Test", "last_name": "Case", "email": email, "password": "Reset@2026"},
    )
    now = 2000000000
    monkeypatch.setattr(otp_service, "time", lambda: now)

    def verify(code):
        return client.post("/auth/verify-reset-code", json={"email": email, "code": code}).json()

    client.post("/auth/request-reset", json={"email": email})
    for _ in range(5):
        assert not verify("000000")["ok"]
    assert not verify(captured[-1])["ok"]
    now += 121
    client.post("/auth/request-reset", json={"email": email})
    now += 601
    assert not verify(captured[-1])["ok"]
    client.post("/auth/request-reset", json={"email": email})
    token = verify(captured[-1])["reset_token"]
    now += 301
    payload = {"email": email, "new_password": "Reset@2027", "reset_token": token}
    assert not client.post("/auth/reset-password", json=payload).json()["ok"]
