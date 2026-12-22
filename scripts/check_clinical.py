"""Smoke-test the Vite preview using synthetic API responses only. No backend checks."""

import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


NOTE = "Synthetic handoff reviewed."
STAMP = "2026-12-20T14:25:00Z"


def check_viewport(browser, url, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, service_workers="block")
    page = context.new_page()
    page.set_default_timeout(7000)
    errors = []
    writes = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    user = {}
    case = dict(id=41, patient_id=41, patient_name="Alex Demo", full_name="Alex Demo", age=62,
                trestbps=145, chol=268, risk_level="High", risk_probability=0.73, priority="Urgent",
                created_at=STAMP, model_version="20260909-065200", escalated=False, status="Pending")
    routine = dict(case, id=42, patient_id=42, full_name="Sam Sample", patient_name="Sam Sample",
                   age=48, trestbps=114, chol=185, risk_level="Low", risk_probability=0.08, priority="Routine")
    rows = [case, routine]
    events = []
    patient = dict(case, first_name="Alex", last_name="Demo")
    history = [dict(patient, id=100 + i, risk_probability=0.4 + i / 100) for i in reversed(range(25))]
    history_requests = []
    history_failed = False

    def mock(route):
        nonlocal history_failed
        req = route.request
        if req.resource_type not in {"xhr", "fetch"} and req.method == "GET":
            return route.continue_()
        path = urlsplit(req.url).path.removeprefix("/api")
        headers = {"Access-Control-Allow-Origin": url, "Access-Control-Allow-Headers": "authorization,content-type",
                   "Access-Control-Allow-Methods": "GET,POST,OPTIONS"}
        if req.method == "OPTIONS":
            return route.fulfill(status=204, headers=headers)
        if path.startswith("/auth/") and "reset" in path:
            assert "authorization" not in req.headers
            if path == "/auth/verify-reset-code":
                assert req.post_data_json["code"] == "123456"
                return route.fulfill(json={"ok":True,"reset_token":"t"*43},headers=headers)
            if path == "/auth/reset-password":
                assert req.post_data_json["reset_token"] == "t"*43
                assert req.post_data_json["new_password"] == "SyntheticOnly!44"
            return route.fulfill(json={"ok":True},headers=headers)
        token = f"synthetic-{user['role']}"
        if path == "/auth/login" and req.method == "POST":
            assert req.post_data_json["email"] == user["email"]
            return route.fulfill(json=dict(ok=True, access_token=token, user=user), headers=headers)
        if path == "/auth/logout" and req.method == "POST":
            return route.fulfill(json={"ok": True}, headers=headers)
        if req.headers.get("authorization") != f"Bearer {token}":
            errors.append(f"Missing or stale synthetic authorization on {path}")
            return route.fulfill(status=401, json={}, headers=headers)
        if req.method == "POST" and path == "/cases/41/escalate" and user["role"] == "Nurse":
            writes.append("escalate")
            case.update(escalated=True, escalation_id=71, status="Escalated")
            events.append(dict(type="Escalation", title="Case 41", description="Sent to doctor", created_at=STAMP))
            return route.fulfill(json={"ok": True, "case": case, "message": "Case escalated."}, headers=headers)
        if req.method == "POST" and path == "/doctor/escalations/71/decision" and user["role"] == "Doctor":
            writes.append("decision")
            payload = req.post_data_json
            case.update(status="Reviewed", doctor_decision=payload["decision"], doctor_note=payload["note"])
            events.append(dict(type="Decision", title="Case 41", description=NOTE, created_at=STAMP))
            return route.fulfill(json={"ok": True, "case": case}, headers=headers)
        if req.method == "POST" and path == "/predict" and user["role"] == "Nurse":
            assert req.post_data_json["age"] == 58 and req.post_data_json["thal"] == 7
            context_data = dict(evidence=[dict(feature="age", summary="Synthetic factor summary", citation_ids=["S1"])],
                                citations=[dict(id="S1", title="Fixture source", excerpt="Synthetic passage")])
            return route.fulfill(headers=headers, json=dict(case_id=43, risk_level="High", risk_probability=.73,
                base_value=.5, all_features=[dict(feature="age", impact=.25), dict(feature="chol", impact=-.02)],
                clinical_context=context_data))
        if req.method == "POST" and path == "/patients/search":
            assert req.post_data_json == {"q": "Alex"}
            return route.fulfill(json=[history[0]], headers=headers)
        if req.method == "POST" and path == "/patients/records":
            body = req.post_data_json
            assert body["first_name"] == "Alex" and body["last_name"] == "Demo"
            assert body["limit"] == 21
            cursor = body.get("before_id")
            history_requests.append(cursor)
            if cursor is not None and not history_failed:
                history_failed = True
                return route.fulfill(status=503, json={}, headers=headers)
            result = [row for row in history if cursor is None or row["id"] < cursor]
            return route.fulfill(json=result[:21], headers=headers)
        responses = {
            "/patients/recent": [history[0]],
            "/auth/me": user,
            "/dashboard/summary": dict(total_users=5, pending_users=2, total_predictions=2, urgent_cases=1,
                                       medium_cases=0, low_cases=1, open_escalations=int(case["status"] == "Escalated")),
            "/predictions/recent": rows,
            "/predictions/urgent": [case],
            "/cases/triage-queue": rows,
            "/doctor/escalations": [case] if case["escalated"] else [],
            "/cases/41/explainability": dict(case=case, patient=dict(name="Alex Demo", id=41, age=62),
                                             risk_level="High", risk_probability=0.73,
                                             risk_increasing_factors=[{"label": "Resting blood pressure"}]),
            "/admin/cases": rows,
            "/admin/audit-log": events,
        }
        if req.method != "GET" or path not in responses:
            errors.append(f"Unexpected {req.method} {path}")
            return route.fulfill(status=404, json={}, headers=headers)
        return route.fulfill(json=responses[path], headers=headers)

    context.route("**/*", mock)
    find = page.locator

    def login(role):
        user.update(id={"Nurse": 11, "Doctor": 12, "Admin": 13}[role], role=role, role_status="approved",
                    email=f"{role.lower()}@example.test", first_name="Taylor", last_name=role)
        find("#email").fill(user["email"])
        find("#password").fill("SyntheticOnly!42")
        find("#loginBtn").click()
        expect(page).to_have_url(url + "/" + role.lower())
        expect(find("#logoutBtn")).to_be_visible()

    def screenshot():
        name = user["role"].lower()
        page.screenshot(path=f"preview/{name}-{width}.png", full_page=True, animations="disabled")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{name} overflow at {width}px"

    def logout():
        find("#logoutBtn").click()
        expect(page).to_have_url(url + "/login")
        expect(find("#loginForm")).to_be_visible()
        assert not errors, errors

    try:
        page.goto(url + "/forgot-password")
        find("#email").fill("recovery@example.com")
        find("#sendResetCodeBtn").click()
        find("#code").fill("123456")
        find("#verifyResetCodeBtn").click()
        find("#newPassword").fill("SyntheticOnly!44")
        find("#confirmPassword").fill("SyntheticOnly!44")
        assert "t"*43 not in page.url + page.evaluate("JSON.stringify([localStorage,sessionStorage])")
        find("#resetPasswordForm button[type=submit]").click()
        expect(page).to_have_url(url + "/login")
        print(f"{width}px: simulated password recovery and token isolation passed")
        login("Nurse")
        page.goto(url + "/assessment")
        page.get_by_role("button", name="Load sample case").click()
        find("#btn").click()
        expect(find(".mt-insight")).to_contain_text("Synthetic factor summary")
        expect(find("#note")).to_contain_text("No triage recommendation was returned")
        find(".mt-insight summary").click()
        expect(page.get_by_text("Synthetic passage", exact=True).first).to_be_visible()
        page.get_by_role("button", name="Lower", exact=True).click()
        expect(find(".mt-insight")).to_contain_text("286")
        page.screenshot(path=f"preview/assessment-{width}.png", full_page=True, animations="disabled")
        find("#age").fill("57")
        expect(find(".mt-insight")).to_be_hidden()
        page.goto(url + "/nurse")
        queue = find("#triageQueueBody")
        expect(queue).to_contain_text("Alex Demo")
        find("#nurseBand").select_option("Low")
        expect(queue).to_contain_text("Sam Sample")
        expect(queue.get_by_role("button", name="Escalate to doctor")).to_be_disabled()
        find("#nurseBand").select_option("all")
        screenshot()
        if width < 700:
            assert queue.evaluate("e => e.closest('.clinical-table-wrap').scrollWidth <= e.closest('.clinical-table-wrap').clientWidth + 1")
        find("#nurseSearch").fill("Alex")
        expect(queue.locator("tr")).to_have_count(1)
        queue.get_by_role("button", name="Escalate to doctor").click()
        expect(find("#confirmEscalation")).to_be_visible()
        assert not writes
        find("#confirmEscalation").click()
        find("#nurseStatus").select_option("sent")
        expect(queue).to_contain_text("Escalated")
        assert writes == ["escalate"]
        page.goto(url + "/patients")
        expect(find(".history-item")).to_have_count(20)
        expect(find(".patient-history-box")).to_contain_text("20 assessments shown")
        page.get_by_role("button", name="Load older").click()
        expect(page.get_by_role("button", name="Retry older assessments")).to_be_visible()
        expect(find(".history-item")).to_have_count(20)
        page.get_by_role("button", name="Retry older assessments").click()
        expect(find(".history-item")).to_have_count(25)
        expect(find(".patient-history-box")).to_contain_text("End of history")
        assert history_requests == [None, 105, 105], history_requests
        find("#patientSearchInput").fill("Alex")
        find("#patientSearchBtn").click()
        expect(find(".history-item")).to_have_count(20)
        print(f"{width}px: patient pagination, retry, and search passed")
        logout()

        login("Doctor")
        find("#doctorSearch").fill("Alex")
        find('button[data-case-id="41"]').first.click()
        find("#viewExplainabilityBtn").click()
        modal = find("#explainabilityModal")
        expect(modal).to_contain_text("Alex Demo")
        modal.get_by_role("button", name="Close").click()
        expect(modal).to_be_hidden()
        find("#doctorDecisionNote").fill(NOTE)
        find(".decision-btn").first.click()
        expect(find("#saveDecision")).to_be_enabled()
        assert writes == ["escalate"]
        screenshot()
        find("#saveDecision").click()
        find("#doctorStatus").select_option("reviewed")
        expect(find('button[data-case-id="41"]').first).to_be_visible()
        assert writes == ["escalate", "decision"] and case["doctor_note"] == NOTE and case["doctor_decision"]
        logout()

        login("Admin")
        find("#viewPredictionLogsBtn").click()
        expect(find("#adminCaseTableBody")).to_contain_text(case["doctor_decision"])
        find("#adminFilter").fill("Alex")
        expect(find("#adminCaseTableBody tr")).to_have_count(1)
        expect(find("#adminCaseTableBody")).to_contain_text("Alex Demo")
        find("#adminFilter").fill("")
        expect(find("#adminCaseTableBody tr")).to_have_count(2)
        screenshot()
        find("#monitorActivityBtn").click()
        expect(find("#adminActivityList")).to_contain_text(NOTE)
        logout()
        assert writes == ["escalate", "decision"]
        print(f"{width}px: synthetic nurse escalation, doctor explanation and decision, admin logs and logout passed")
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=os.getenv("DEMO_URL", "http://127.0.0.1:4173"))
    args = parser.parse_args()
    Path("preview").mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            for width, height in [(1440, 900), (390, 844)]:
                check_viewport(browser, args.url.rstrip("/"), width, height)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
