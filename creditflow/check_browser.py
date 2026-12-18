"""Run against a local Streamlit instance with Playwright and Chromium."""
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    page = browser.new_page()
    page.on("pageerror", lambda exc: print("Browser error:", exc))
    page.goto("http://127.0.0.1:8501")
    frame = page.frame_locator('iframe[src*="creditflow"]')
    expect(frame.locator("#mode")).to_contain_text("Python scorer", timeout=30000)

    def check(status):
        frame.locator("#submit").click()
        expect(frame.locator("#result .status")).to_have_text(status, timeout=20000)

    check("Approved")
    frame.locator("#traceTab").click()
    for token in ("554.54", "17.94%", "33.32%"):
        expect(frame.locator("#trace")).to_contain_text(token)
    frame.locator("#back").click()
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
    browser.close()
    print("PASS • Streamlit and Chromium, desktop and mobile viewport")
