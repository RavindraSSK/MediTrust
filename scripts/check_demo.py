"""Run against Vite preview with Python Playwright and Chromium installed."""

import argparse
import os
import re

from playwright.sync_api import expect, sync_playwright


def check_viewport(browser, url, baseline, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, service_workers="block")
    page = context.new_page()
    errors = []
    requests = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def record(request):
        if request.resource_type in {"fetch", "xhr"}:
            requests.append((request.method, request.url))

    def check_layout():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"Overflow at {width}px"

    context.on("request", record)
    demo_link = page.get_by_role("link", name=re.compile("explore demo", re.I))
    test = page.get_by_test_id
    page.goto(url + "/")
    expect(demo_link).to_be_visible()
    if not baseline:
        check_layout()
        expect(page.get_by_role("heading", level=1)).to_contain_text("cardiac risk score")
        page.get_by_role("button", name="Case 02").click()
        expect(page.get_by_role("heading", name=re.compile("Medium risk band"))).to_be_visible()
        page.screenshot(path=f"preview/landing-{width}.png", full_page=True, animations="disabled")
        expect(demo_link).to_have_attribute("href", "/demo?case=medium")
        if width < 900:
            page.get_by_role("link", name=re.compile("Open case 02")).click()
        else:
            demo_link.click()
        expect(page).to_have_url(url + "/demo")
        page.go_back()
        expect(page.get_by_role("button", name="Case 02")).to_have_attribute("aria-pressed", "true")
        page.go_forward()
        expect(page).to_have_url(url + "/demo")
        expect(test("case-medium")).to_have_attribute("aria-pressed", "true")
        test("start").click()
        expect(test("score")).to_contain_text("Medium")
        page.reload()
        expect(test("score")).to_contain_text("Medium")
        page.get_by_role("link", name="MediTrust", exact=True).click()
        expect(page).to_have_url(url + "/?case=medium")
        page.locator("summary").click()
        expect(page.get_by_text("Read the model card", exact=False)).to_be_visible()
        page.get_by_role("link", name="Clinician sign in").click()
        expect(page).to_have_url(url + "/login")
        expect(page.locator("#loginForm")).to_be_visible()
        page.screenshot(path=f"preview/login-{width}.png", full_page=True, animations="disabled")
        page.get_by_role("link", name="MediTrust", exact=True).click()
        expect(page).to_have_url(url + "/")
        expect(demo_link).to_have_attribute("href", "/demo?case=high")
        print(f"{width}px: landing, case transfer, reload, model details and sign-in passed")
    demo_link.focus()
    demo_link.press("Enter")
    expect(page).to_have_url(url + "/demo")
    if baseline:
        page.get_by_role("link", name="Open Assessment").click()
        expect(page).to_have_url(url + "/")
        expect(demo_link).to_be_visible()
        print(f"{width}px: signed-out Open Assessment redirects to login")
    else:
        expect(test("start")).to_be_visible()
        check_layout()
        scores = {}
        for band, following in (("high", "medium"), ("medium", "low"), ("low", "high")):
            expect(test("case-" + band)).to_have_attribute("aria-pressed", "true")
            if band == "high":
                page.locator("summary").click()
                test("start").click()
                test("reset").click()
                expect(page.locator("details[open]")).to_have_count(0)
                page.reload()
                expect(test("start")).to_be_visible()
                expect(test("score")).to_be_hidden()
            test("start").click()
            expect(test("score")).to_contain_text(re.compile(r"\d"))
            scores[band] = test("score").inner_text()
            expect(test("shap")).to_be_visible()
            test("citation").click()
            expect(test("passage")).to_be_visible()
            expect(test("passage")).to_contain_text(re.compile(r"\S"))
            check_layout()

            if band == "high":
                test("escalate").dblclick()
                expect(test("review")).to_be_visible()
                page.reload()
                expect(test("review")).to_be_visible()
                expect(test("score")).to_have_text(scores[band])
                other = browser.new_context(service_workers="block")
                other.on("request", record)
                second = other.new_page()
                second.goto(url + "/demo")
                expect(second.get_by_test_id("start")).to_be_visible()
                expect(second.get_by_test_id("review")).to_be_hidden()
                expect(second.get_by_test_id("complete")).to_be_hidden()
                other.close()
            elif band == "medium":
                test("escalate").click()
            else:
                expect(test("escalate")).to_be_hidden()

            if band != "low":
                test("review").click()
                test("finish").click()
            expect(test("complete")).to_be_visible()
            for field in ("score", "shap", "citation"):
                expect(test(field)).to_be_visible()
            check_layout()
            test("next").click()
            expect(test("case-" + following)).to_have_attribute("aria-pressed", "true")
            expect(test("score")).to_be_hidden()
            expect(test("start")).to_be_visible()
            expect(test("complete")).to_be_hidden()
            expect(test("review")).to_be_hidden()
        test("case-medium").click()
        expect(test("case-medium")).to_have_attribute("aria-pressed", "true")
        test("case-low").click()
        expect(test("case-low")).to_have_attribute("aria-pressed", "true")
        test("case-high").click()
        expect(test("case-high")).to_have_attribute("aria-pressed", "true")
        assert len(set(scores.values())) == 3, scores
        assert not requests, f"Unexpected network activity in public demo: {requests}"
        print(f"{width}px: three distinct cases, evidence, reset, reload and session isolation passed")

    page.goto(url + "/assessment?demo=true")
    expect(page).to_have_url(url + ("/" if baseline else "/login"))
    expect(page.locator("#loginForm")).to_be_visible()
    expect(demo_link).to_be_visible()
    assert not errors, errors
    context.close()
    print(f"{width}px: direct signed-out assessment remains protected")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="Reproduce the old preview redirect")
    parser.add_argument("--url", default=os.getenv("DEMO_URL", "http://127.0.0.1:4173"))
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            for width, height in [(1440, 900), (390, 844)]:
                check_viewport(browser, args.url.rstrip("/"), args.baseline, width, height)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
