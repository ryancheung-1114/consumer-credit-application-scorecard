"""Run against separate customer and risk servers. Only fictional examples."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as playwright, TemporaryDirectory() as tmp:
    browser = playwright.chromium.launch()
    page = browser.new_page()
    page.on("pageerror", lambda exc: print("Browser error:", exc))
    page.goto("http://127.0.0.1:8501")
    frame = page.frame_locator('iframe[src*="creditflow"]')
    expect(frame.locator("#mode")).to_contain_text("Customer demo", timeout=30000)
    expect(frame.locator("#traceTab")).to_have_count(0)

    def check(status):
        frame.locator("#submit").click()
        expect(frame.locator("#result .status")).to_have_text(status, timeout=20000)

    check("Approved")
    with page.expect_download() as event:
        frame.locator("#receipt").click()
    receipt = Path(tmp) / "case.json"
    event.value.save_as(receipt)
    doc = json.loads(receipt.read_text())
    assert set(doc) == {"simulation", "application"}
    assert "scorecard" not in str(doc) and "util" not in str(doc)
    frame.locator("#t60").click()
    check("Declined")
    page.set_viewport_size({"width": 390, "height": 844})
    frame.locator("#case").select_option("LC-03")
    check("Counteroffer")
    expect(frame.locator("#result")).to_contain_text("$8,700.00")
    frame.locator("#accept").click()
    expect(frame.locator("#result")).to_contain_text("Offer accepted")
    frame.locator("#case").select_option("LC-06")
    check("Manual review")
    print("PASS • detached customer UI and minimal application receipt")

    risk = browser.new_page()
    risk.set_default_timeout(20000)
    risk.goto("http://127.0.0.1:8502")
    def errors():
        err = risk.locator('[data-testid="stException"]')
        if err.count():
            raise AssertionError(err.first.inner_text())

    try:
        expect(risk.get_by_text("Decision trace",exact=True)).to_have_count(0)
        risk.get_by_label("Staff passphrase", exact=True).fill(os.environ["RISK_PASSWORD"])
        risk.get_by_role("button", name="Sign in",exact=True).click()
        expect(risk.get_by_text("Decision trace",exact=True)).to_be_visible()
        risk.get_by_label("Officer alias", exact=True).fill("Demo")
        risk.get_by_label("Reason / evidence", exact=True).fill("Verify latest statement")
        risk.get_by_role("button", name="Record decision").click()
        expect(risk.get_by_text("Officer · Documents requested", exact=True)).to_be_visible()
        risk.get_by_text("Import a demo application",exact=True).click()
        risk.locator('input[type=file]').set_input_files(receipt)
        risk.get_by_role("button",name="Import & rescore").click()
        expect(risk.get_by_text("554.54",exact=True).first).to_be_visible()
        risk.get_by_role("tab",name="Risk strategy").click()
        expect(risk.get_by_text("56,539",exact=True).first).to_be_visible()
        expect(risk.get_by_text("0.6449",exact=True).first).to_be_visible()
        slider = risk.get_by_role("slider").first
        slider.press("ArrowRight")
        expect(risk.get_by_text("43,370",exact=True).first).to_be_visible()
        errors()
        risk.get_by_role("button",name="Sign out").click()
        expect(risk.get_by_label("Staff passphrase",exact=True)).to_be_visible()
    except Exception:
        errors()
        print(risk.locator("body").inner_text()[:2200])
        raise
    browser.close()
    print("PASS • risk login, review, handoff, rescoring, strategy simulation and logout")
