"""Real local Vite + FastAPI smoke test. Only run against disposable test SQLite."""

import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

WEB = "http://127.0.0.1:4173"
API = "http://127.0.0.1:8001"


def check(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 950})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(15000)
    find = page.locator
    page.goto(WEB + "/login")
    find("#email").fill("admin@example.com")
    find("#password").fill("TestAdmin@2026")
    with page.expect_response(lambda r: r.url == API + "/auth/login" and r.request.method == "POST") as login:
        find("#loginBtn").click()
    expect(page).to_have_url(WEB + "/admin")
    admin = {"Authorization": "Bearer " + login.value.json()["access_token"]}

    # Use independent real role tokens to verify that this exact case persists through handoff.
    def request(method, path, headers=None, body=None):
        response = page.request.fetch(API + path, method=method, headers=headers, data=body)
        assert response.ok, (method, path, response.status)
        return response.json()

    def provision(role):
        email = f"{role.lower()}{uuid4().hex[:8]}@example.com"
        credentials = dict(email=email, password=role + "@2026")
        request("POST", "/auth/register", body=dict(credentials, first_name=role, last_name="User", role=role))
        users = request("GET", "/admin/users", admin)
        uid = next(u["id"] for u in users if u["email"] == email)
        request("PATCH", f"/admin/users/{uid}/role-status", admin, {"role_status": "approved"})
        token = request("POST", "/auth/login", body=credentials)["access_token"]
        return {"Authorization": "Bearer " + token}, credentials, uid

    nurse, credentials, nurse_id = provision("Nurse")
    doctor, _, doctor_id = provision("Doctor")
    request("POST", "/admin/doctor-nurse-assignments", admin, {"nurse_id": nurse_id, "doctor_id": doctor_id})
    page = browser.new_page(viewport={"width": 1440, "height": 950})
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    find = page.locator
    page.goto(WEB + "/login")
    find("#email").fill(credentials["email"])
    find("#password").fill(credentials["password"])
    with page.expect_response(lambda r: r.url == API + "/auth/login" and r.request.method == "POST") as ui_login:
        find("#loginBtn").click()
    expect(page).to_have_url(WEB + "/nurse")
    assert not page.evaluate("localStorage.getItem('meditrust_token')")
    ui_token = ui_login.value.json()["access_token"]

    page.goto(WEB + "/assessment")
    page.get_by_role("button", name="Load sample case").click()
    with page.expect_response(
        lambda r: r.url == API + "/predict" and r.request.method == "POST", timeout=90000
    ) as result:
        find("#btn").click()
    assert result.value.ok, result.value.status
    data = result.value.json()
    score = data["risk_probability"]
    assert data["risk_level"] == "High" and data["thresholds"]["rule_in"] <= score <= 1
    expect(find("#riskLevel")).to_have_text("High")
    display = f"{score * 100:.1f}%" if score <= 0.999 else ">99.9%"
    expect(find("#riskScore")).to_have_text(display)
    expect(find(".mt-limitations")).to_contain_text("nearest cutoff")
    expect(find(".mt-factors")).to_contain_text(data["model_version"])
    features = data["all_features"]
    assert len(features) == 13 and abs(data["base_value"] + sum(x["impact"] for x in features) - score) < 0.0001
    factors = find("button.mt-factor")
    expect(factors).to_have_count(13)
    second = factors.nth(1)
    label = second.locator("span").first.inner_text()
    second.click()
    expect(second).to_have_attribute("aria-pressed", "true")
    expect(find(".mt-insight h3")).to_contain_text(label)
    factors.first.click()
    context = data["clinical_context"]
    assert context["mode"] == "template" and context["model_output"]["risk_probability"] == score
    sources = {s["id"]: s for s in context["citations"]}
    assert len(sources) >= 4
    panel = find(".mt-full-context")
    panel.locator("summary").first.click()
    expect(panel.locator(".model-output-echo")).to_contain_text(display)
    expect(panel.locator(".context-narrative")).to_contain_text(display)
    cite = panel.locator(".context-narrative button.cite").first
    expect(cite).to_be_visible()
    source = sources[cite.inner_text().strip(" []")]
    cite.click()
    passage = panel.locator(".mt-passage").first
    expect(passage).to_be_visible()
    expect(passage).to_contain_text(source["excerpt"])
    expect(passage.locator("a").first).to_have_attribute("href", source["url"])
    expect(find("#riskLevel")).to_have_text("High")
    display = f"{score * 100:.1f}%" if score <= 0.999 else ">99.9%"
    expect(find("#riskScore")).to_have_text(display)
    Path("preview").mkdir(exist_ok=True)
    page.screenshot(path="preview/live.png", full_page=True, animations="disabled")
    print("Live assessment", data["model_version"], score, "13 SHAP factors,", len(sources), "sources")
    assert not errors, errors

    case_id = data["case_id"]
    escalation = request("POST", f"/cases/{case_id}/escalate", nurse)
    assert escalation["ok"]
    eid = escalation["case"]["escalation_id"]
    decision = {"decision": "Immediate physician review", "note": "Synthetic smoke test"}
    saved = request("POST", f"/doctor/escalations/{eid}/decision", doctor, decision)
    assert saved["case"]["status"] == "Reviewed" and saved["case"]["doctor_decision"] == decision["decision"]
    review = request("GET", f"/cases/{case_id}/explainability", doctor)
    assert review["clinical_context"]["generated_at"] == context["generated_at"]
    with page.expect_response(lambda r: r.url == API + "/auth/logout" and r.request.method == "POST") as logged_out:
        find("#logoutBtn").click()
    assert logged_out.value.ok
    assert page.request.get(API + "/auth/me", headers={"Authorization": "Bearer " + ui_token}).status == 401
    assert not page.evaluate("sessionStorage.getItem('meditrust_token')")
    print("Browser logout revoked session")
    print("Real API handoff and persisted evidence verified for case", case_id)


if __name__ == "__main__":
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            check(chromium)
        finally:
            chromium.close()
