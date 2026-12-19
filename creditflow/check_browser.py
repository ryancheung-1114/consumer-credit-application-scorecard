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
    page.set_viewport_size({"width": 1280, "height": 1024})
    page.goto("http://127.0.0.1:8501")
    frame = page.frame_locator('iframe[src*="creditflow"]')
    expect(frame.locator("#mode")).to_contain_text("Customer demo", timeout=30000)
    expect(frame.locator(".brand")).to_have_text("RyanCredit")
    expect(page).to_have_title("RyanCredit · Personal loan")
    expect(frame.locator("#traceTab")).to_have_count(0)
    expect(frame.locator("#payment")).to_have_text("$341.78")
    def layout():
        # Read all widths at one layout pass after the responsive iframe has resized.
        viewport = page.viewport_size["width"]
        expect(frame.locator("#estimate")).to_be_visible()
        expect(frame.locator("body")).to_have_css("width", f"{viewport}px")
        sizes = frame.locator("body").evaluate("""el => ({
            scroll:el.scrollWidth, client:el.clientWidth,
            card:document.getElementById("estimate").clientWidth,
            button:document.getElementById("submit").clientWidth
        })""")
        assert sizes["scroll"] <= sizes["client"]+1, sizes
        if viewport <= 760:
            assert min(sizes["card"],sizes["button"]) >= viewport-36, sizes
        assert frame.locator("#loan").evaluate("""el=>[...el.querySelectorAll('button,select')].every(
            b=>b.scrollWidth<=b.clientWidth+2)""")
    layout()
    frame.locator("#plus").click()
    expect(frame.locator("#amount")).to_have_value("10,100")
    frame.locator("#minus").click()
    frame.locator("#amount").fill("8123")
    expect(frame.locator("#submit")).to_be_disabled()
    frame.locator('[data-amount="20000"]').click()
    expect(frame.locator("#amount")).to_have_value("20,000")
    frame.locator("#range").press("ArrowRight")
    expect(frame.locator("#amount")).to_have_value("20,100")
    frame.locator('[data-amount="10000"]').click()
    frame.locator("#t60").click()
    expect(frame.locator("#payment")).to_have_text("$232.68")
    expect(frame.locator("#i60")).to_contain_text("$3,961.04")
    frame.locator("#t36").click()
    frame.locator("#submit").click()
    frame.locator("#income").fill("0")
    expect(frame.locator("#submit")).to_be_disabled()
    frame.locator("#reset").click()
    frame.locator("#back").click()
    def check(status):
        frame.locator("#submit").click()
        expect(frame.locator("#details")).to_be_visible()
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
    frame.locator("#edit").click()
    frame.locator("#t60").click()
    check("Declined")
    page.set_viewport_size({"width": 390, "height": 844})
    frame.locator("#case").select_option("LC-03")
    frame.locator("#lang").click()
    expect(frame.locator("#heading")).to_have_text("私人貸款試算")
    expect(frame.locator("#amount")).to_have_value("25,000")
    layout()
    frame.locator("#lang").click()
    check("Counteroffer")
    expect(frame.locator("#result")).to_contain_text("$8,700.00")
    frame.locator("#lang").click()
    expect(frame.locator("#result .status")).to_have_text("可獲批較低金額")
    expect(frame.locator("#result")).to_contain_text("$8,700.00")
    frame.locator("#lang").click()
    frame.locator("#accept").click()
    expect(frame.locator("#result")).to_contain_text("Offer accepted")
    page.set_viewport_size({"width": 320, "height": 750})
    frame.locator("#case").select_option("LC-06")
    frame.locator("#amount").fill("40000")
    layout()
    check("Manual review")
    print("PASS • loan steps, calculator, language, mobile layout, decisions and receipt")
    risk = browser.new_page()
    risk.set_default_timeout(20000)
    risk.goto("http://127.0.0.1:8502")
    def errors():
        err = risk.locator('[data-testid="stException"]')
        if err.count():
            raise AssertionError(err.first.inner_text())

    try:
        expect(risk.locator(".cf-head")).to_contain_text("RyanCredit")
        expect(risk).to_have_title("RyanCredit · Risk Console")
        expect(risk.get_by_text("Decision trace",exact=True)).to_have_count(0)
        risk.get_by_label("Staff passphrase", exact=True).fill("incorrect-test-value")
        risk.get_by_role("button", name="Sign in", exact=True).click()
        expect(risk.get_by_text("Sign-in failed.", exact=True)).to_be_visible()
        expect(risk.get_by_text("Decision trace", exact=True)).to_have_count(0)
        assert len(os.environ["RISK_PASSWORD"]) == 16
        risk.get_by_label("Staff passphrase", exact=True).fill(os.environ["RISK_PASSWORD"])
        risk.get_by_role("button", name="Sign in",exact=True).click()
        expect(risk.get_by_text("Decision trace",exact=True)).to_be_visible()
        risk.get_by_label("Officer alias", exact=True).fill("Demo")
        risk.get_by_label("Reason / evidence", exact=True).fill("Verify latest statement")
        risk.get_by_role("button", name="Record decision").click()
        expect(risk.get_by_text("Officer · Documents requested", exact=True)).to_be_visible()
        risk.get_by_text("Import a demo application",exact=True).click()
        risk.locator('input[type=file]').first.set_input_files(receipt)
        risk.get_by_role("button",name="Import & rescore").click()
        expect(risk.get_by_text("554.54",exact=True).first).to_be_visible()
        risk.get_by_role("tab",name="Risk strategy").click()
        expect(risk.get_by_text("56,539",exact=True).first).to_be_visible()
        expect(risk.get_by_text("0.6449",exact=True).first).to_be_visible()
        slider = risk.get_by_role("slider").first
        slider.press("ArrowRight")
        expect(risk.get_by_text("43,370",exact=True).first).to_be_visible()
        errors()
        risk.get_by_role("tab", name="Policy lab").click()
        expect(risk.get_by_text("Offered limit $8,700 → $1,400", exact=False)).to_be_visible()
        risk.get_by_text("Edit decision rules & risk appetite", exact=True).click()
        risk.get_by_role("button", name="Reset to champion").click()
        expect(risk.get_by_text("Offered limit $8,700 → $8,700", exact=False)).to_be_visible()
        risk.get_by_role("button", name="Try 35% DSR").click()
        expect(risk.get_by_text("Offered limit $8,700 → $1,400", exact=False)).to_be_visible()
        with risk.expect_download() as download:
            risk.get_by_text("Save challenger JSON", exact=True).click()
        rules = json.loads(download.value.path().read_text())
        assert rules["rules"]["dsr_pct"] == 35
        errors()
        print("PASS • authenticated Policy lab, DSR change, reset and JSON export")
        risk.get_by_role("button",name="Sign out").click()
        expect(risk.get_by_label("Staff passphrase",exact=True)).to_be_visible()
    except Exception:
        errors()
        print(risk.locator("body").inner_text()[:2200])
        raise
    browser.close()
    print("PASS • risk login, review, handoff, rescoring, strategy simulation and logout")
