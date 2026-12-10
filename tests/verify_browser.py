"""Headless Playwright Chromium verification for EPIDOXA UI, SQLite DB, Hindi, Stress Test, and Shocks."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from epidoxa.api import create_app  # noqa: E402

SHOTS_DIR = ROOT / "docs" / "screenshots"


def wait_for_server(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    with httpx.Client(trust_env=False, timeout=2.0) as client:
        while time.time() < deadline:
            try:
                resp = client.get(url)
                if resp.status_code == 200:
                    return
            except Exception:
                time.sleep(0.25)
    raise RuntimeError(f"Server at {url} did not become ready within {timeout}s")


def main() -> None:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    port = 8767
    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    errors: list[str] = []
    try:
        wait_for_server(f"http://127.0.0.1:{port}/api/health")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_selector(".company-item")
            page.wait_for_function("document.getElementById('pill-db-text').textContent.includes('50 NSE')")
            page.wait_for_function("document.getElementById('dossier-title').textContent.includes('Company A')")
            page.wait_for_timeout(400)  # let CSS entrance animations settle for screenshot

            page.wait_for_selector("#forecast-chart svg polyline")
            assert page.locator("#stances-grid .stance-card").count() == 3
            page.screenshot(path=str(SHOTS_DIR / "01_desktop_baseline.png"), full_page=True)

            # Verify Theme Switcher works cleanly (Midnight -> Warm Light -> Midnight)
            page.click("#btn-theme")
            assert page.evaluate("document.documentElement.dataset.theme") == "warm"
            page.click("#btn-theme")
            assert page.evaluate("document.documentElement.dataset.theme") is None

            # Test Caught Hallucinations citation toggle
            page.click("#cite-mode-rejected")
            page.wait_for_function("document.getElementById('custody-summary').textContent.includes('rejected')")
            page.click("#cite-mode-company")

            # Click Company A17, test Hinglish + Hindi + Listen & Stop Audio
            page.locator(".company-item", has_text="Company A17").click()
            page.wait_for_function("document.getElementById('dossier-title').textContent.includes('Company A17')")
            page.click("#lang-hi")
            assert "chance" in page.locator("#explain-text").inner_text().lower()
            page.click("#lang-dev")
            assert "कंपनी" in page.locator("#explain-text").inner_text()
            page.click("#btn-speak")
            page.wait_for_function("document.getElementById('btn-stop-speak').disabled === false")
            page.click("#btn-stop-speak")
            page.wait_for_function("document.getElementById('btn-stop-speak').disabled === true")

            # Test Tamper Probe dialog
            page.locator(".tamper-btn").first.click()
            page.wait_for_selector("#tamper-dialog[open]")
            page.click("#run-tamper-check")
            page.wait_for_function("document.getElementById('tamper-outcome').textContent.includes('TAMPERED')")
            page.click("#close-tamper")

            # Test Shield tab
            page.click("button[data-tab='shield']")
            page.wait_for_selector("#panel-shield:not(.hidden)")

            # Test Portfolio tab + Drawdown Stress Test
            page.click("button[data-tab='portfolio']")
            page.wait_for_selector("#panel-portfolio:not(.hidden)")
            page.click("#btn-stress-test")
            page.wait_for_function("document.getElementById('stress-result').textContent.includes('Drawdown Circuit Breaker')")

            # Switch to Live Market Shock Lab and run all 3 judge shocks
            page.click("#btn-jump-shock")
            page.wait_for_selector("#panel-shock:not(.hidden)")

            page.click("button[data-preset='poisoned']")
            page.wait_for_function(
                "document.getElementById('shock-result').textContent.includes('DNA v2') && "
                "document.getElementById('shock-result').textContent.includes('Canary leaks: 0')"
            )

            page.click("button[data-preset='fake_fraud']")
            page.wait_for_function(
                "document.getElementById('shock-result').textContent.includes('DNA v3') && "
                "document.getElementById('shock-result').textContent.includes('Fundamental Δp = +0.00%')"
            )

            page.click("button[data-preset='rbi_hike']")
            page.wait_for_function(
                "document.getElementById('shock-result').textContent.includes('DNA v4') && "
                "document.getElementById('shock-result').textContent.includes('75 bps') && "
                "document.querySelectorAll('#shock-result .shock-table tbody tr').length > 0 && "
                "document.querySelectorAll('#shock-result .check-card').length === 4 && "
                "document.querySelectorAll('#shock-result .mini-agent-card').length === 3"
            )
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS_DIR / "02_live_rbi_shock_dna.png"), full_page=True)

            # Verify unified Step 2 custom scandal rumour test shows crystal-clear FAKE/UNVERIFIED explanation
            page.fill("#shock-company", "A37")
            page.select_option("#shock-source-type", "social|social")
            page.fill("#shock-text", "CEO caught in the scandal")
            page.click("#btn-run-shock")
            page.wait_for_function(
                "document.getElementById('shock-result').textContent.includes('DNA v5') && "
                "document.getElementById('shock-result').textContent.includes('UNVERIFIED RUMOUR FLAGGED') && "
                "document.querySelectorAll('#shock-result .check-card').length === 4"
            )
            page.wait_for_timeout(250)
            page.screenshot(path=str(SHOTS_DIR / "04_fake_scandal_check.png"), full_page=True)

            # Verify live upload of external mixed real+fake dataset & audit banner
            bundle_path = ROOT / "sample_upload_dataset" / "mixed_market_bundle.json"
            page.set_input_files("#dataset-upload", str(bundle_path))
            page.wait_for_function(
                "!document.getElementById('upload-audit-banner').classList.contains('hidden') && "
                "document.getElementById('upload-audit-banner').textContent.includes('12 Companies Loaded') && "
                "document.getElementById('pill-db-text').textContent.includes('12 NSE')"
            )
            page.click("button[data-tab='debate']")
            page.wait_for_timeout(250)
            page.screenshot(path=str(SHOTS_DIR / "05_uploaded_mixed_dataset.png"), full_page=True)

            # Restore built-in 50 NSE universe cleanly
            page.click("#btn-restore-default")
            page.wait_for_function("document.getElementById('pill-db-text').textContent.includes('50 NSE')")

            # Verify mobile 390x844 layout with zero horizontal overflow
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(250)
            overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
            assert not overflow, "Mobile layout overflowed horizontally"
            page.screenshot(path=str(SHOTS_DIR / "03_mobile_view.png"), full_page=False)

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3)

    assert not errors, f"Browser errors detected: {errors}"
    print("Playwright verification PASSED. Screenshots saved to:", SHOTS_DIR)


if __name__ == "__main__":
    main()
