"""Walk through a running AquaWatch in a real browser and save screenshots.

    python scripts/browser_check.py http://localhost:8501

Needs `pip install playwright` and Chrome. Exits with an error if a step fails.
"""

import re
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "screenshots"
CSV = "date,consumption,unit,occupants\n" + "".join(
    f"2026-01-{d:02d},{380 + 7 * (d % 5)},litres,4\n" for d in range(1, 29)) + "2026-01-29,abc,litres,4\n2026-01-30,1.2,kilolitres,4\n"


def main(url: str, save: bool) -> None:
    SHOTS.mkdir(exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1360, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(90_000)
        expect.set_options(timeout=90_000)

        def shot(name: str, full: bool = True) -> None:
            page.wait_for_timeout(1800)
            expect(page.get_by_test_id("stException")).to_have_count(0)
            if save:
                if full:  # Streamlit scrolls inside the page, so grow the window to fit
                    h = page.evaluate("document.querySelector('[data-testid=stMainBlockContainer]').scrollHeight")
                    page.set_viewport_size({"width": 1360, "height": min(max(900, h + 20), 2600)})
                    page.wait_for_timeout(900)
                page.screenshot(path=SHOTS / f"{name}.png")
                page.set_viewport_size({"width": 1360, "height": 900})

        def go(label: str) -> None:
            page.get_by_test_id("stSidebarNav").get_by_role("link", name=label).click()

        page.goto(url)
        expect(page.get_by_role("heading", name="Know where your water goes")).to_be_visible()
        shot("welcome")

        go("My records")
        page.get_by_label("Water used").first.fill("450")
        page.get_by_role("button", name="Save record").click()
        expect(page.get_by_text(re.compile("^Saved 450 L"))).to_be_visible()
        print("ok  add a record")

        go("Upload CSV")
        path = Path(tempfile.mkdtemp()) / "use.csv"
        path.write_text(CSV)
        page.locator("input[type=file]").set_input_files(path)
        expect(page.get_by_text("29 days ready to import")).to_be_visible()
        shot("upload")
        page.get_by_role("button", name="Import these records").click()
        expect(page.get_by_text(re.compile("You now have 30 days"))).to_be_visible()
        print("ok  upload and import a CSV")
        page.wait_for_timeout(1500)
        page.goto(url)
        expect(page.get_by_text("30 days recorded")).to_be_visible()
        print("ok  records are still there after a refresh")
        go("Unusual use")
        expect(page.get_by_text(re.compile("30 Jan 2026: 1,200 L"))).to_be_visible()
        print("ok  spike in the upload is flagged")
        page.get_by_test_id("stExpander").get_by_text("Not a leak", exact=True).first.click()
        expect(page.get_by_text("You marked 1 day as not a leak")).to_be_visible()
        print("ok  a warning can be marked as not a leak")
        page.get_by_role("tab", name="Overnight meter test").click()
        page.get_by_label("Bedtime reading, in kilolitres").fill("100")
        page.get_by_label("Morning reading, in kilolitres").fill("100.014")
        page.get_by_role("button", name="Check the result").click()
        expect(page.get_by_text("2.0 L an hour")).to_be_visible()
        shot("meter_test")
        print("ok  overnight meter test")

        page.get_by_role("button", name="Remove all records").click()
        page.get_by_role("dialog").get_by_role("button", name="Remove all records").click()
        expect(page.get_by_text("30 days recorded")).to_have_count(0)
        page.wait_for_timeout(1500)
        page.goto(url)
        expect(page.get_by_role("heading", name="Know where your water goes")).to_be_visible()
        page.wait_for_timeout(2000)
        expect(page.get_by_text("days recorded")).to_have_count(0)
        print("ok  removed records stay removed")
        page.get_by_text("Remember my records on this device").click()
        expect(page.get_by_text("Records are lost when you close")).to_be_visible()
        page.wait_for_timeout(1500)
        page.goto(url)
        expect(page.get_by_text("Records are lost when you close")).to_be_visible()
        print("ok  turning off saving is remembered")
        page.get_by_text("Remember my records on this device").click()
        expect(page.get_by_text("Records are lost when you close")).to_have_count(0)
        page.get_by_role("button", name="Open example: Family of four (synthetic)").click()
        expect(page.locator(".aw-reg")).to_be_visible()
        expect(page.locator(".js-plotly-plot")).to_have_count(3)
        shot("overview")
        print("ok  overview with charts")
        for label, name in (("My records", "records"), ("Unusual use", "unusual_use"), ("Forecast", "forecast")):
            go(label)
            expect(page.get_by_role("heading", name=label, exact=True, level=1)).to_be_visible()
            if name == "records":
                page.get_by_role("tab", name="History").click()
                page.get_by_text("Monthly", exact=True).click()
                expect(page.locator(".js-plotly-plot").first).to_be_visible()
            shot(name)
            print("ok ", label.lower())
        go("Unusual use")
        page.get_by_role("tab", name="Hourly readings").click()
        page.get_by_text("Family of four with a constant leak (synthetic)").click()
        expect(page.get_by_text(re.compile("Water flowed in every hour"))).to_be_visible()
        shot("hourly_check")
        print("ok  hourly check")

        go("Bill estimate")
        page.get_by_role("spinbutton", name="Price per kilolitre (₹)").fill("20")
        page.get_by_role("button", name="Save tariff").click()
        expect(page.get_by_text("Estimated total")).to_be_visible()
        shot("bill")
        print("ok  bill")
        go("Household needs")
        page.get_by_role("spinbutton", name="Occupants", exact=True).fill("5")
        page.get_by_role("button", name="Update the estimate").click()
        expect(page.get_by_text("For 5 occupants")).to_be_visible()
        shot("household")
        print("ok  household")
        for label, name in (("Ways to save", "save_water"), ("About and method", "about")):
            go(label)
            expect(page.get_by_role("heading", name=label, exact=True, level=1)).to_be_visible()
            shot(name)
            print("ok ", label.lower())

        phone = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        phone.set_default_timeout(90_000)
        phone.goto(url)
        phone.get_by_role("button", name="Open example: Family of four (synthetic)").click()
        expect(phone.locator(".aw-reg")).to_be_visible()
        phone.wait_for_timeout(2500)
        wide = phone.evaluate("document.documentElement.scrollWidth > innerWidth")
        if save:
            phone.screenshot(path=SHOTS / "phone.png")
        assert not wide, "page scrolls sideways on a phone"
        print("ok  phone")
        browser.close()
    assert not errors, errors
    print("All steps passed.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8501", save="--no-screenshots" not in sys.argv)
