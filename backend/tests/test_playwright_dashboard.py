#!/usr/bin/env python3
"""
Playwright Automated Web UI Test for CN466 Cucumber IoT Service (Lab 8).
Verifies that the Environmental Monitor dashboard displays real-time telemetry:
- Temperature (°C)
- Humidity (%)
- Atmospheric Pressure (hPa)
- Active Node ID & Last Updated Timestamp
Takes a screenshot for the laboratory report.
"""

import os
import sys
import time

try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

from playwright.sync_api import sync_playwright

def run_dashboard_ui_test(dashboard_url="http://127.0.0.1:5000/dashboard", screenshot_path="backend/tests/screenshots/dashboard_live.png"):
    print(f"\n[Playwright] Starting Web UI Test on: {dashboard_url}")
    os.makedirs(os.path.dirname(screenshot_path), exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        print("[Playwright] Navigating to dashboard...")
        page.goto(dashboard_url, wait_until="networkidle", timeout=15000)

        # 1. Verify Page Title
        title = page.title()
        print(f"[Playwright] Page Title: '{title}'")
        assert "Cucumber" in title, f"Expected 'Cucumber' in title, got: {title}"

        # 2. Wait for live sensor data to populate (JavaScript fetch)
        print("[Playwright] Waiting for live telemetry metrics to update...")
        page.wait_for_function("document.getElementById('temp-val').innerText !== '--'", timeout=10000)

        # 3. Extract DOM values
        temp_text = page.locator("#temp-val").inner_text().strip()
        humidity_text = page.locator("#humidity-val").inner_text().strip()
        pressure_text = page.locator("#pressure-val").inner_text().strip()
        node_text = page.locator("#node-val").inner_text().strip()
        timestamp_text = page.locator("#timestamp-val").inner_text().strip()

        print("\n--- [Playwright] Extracted Dashboard Readings ---")
        print(f"  Node ID    : {node_text}")
        print(f"  Temperature: {temp_text} °C")
        print(f"  Humidity   : {humidity_text} %")
        print(f"  Pressure   : {pressure_text} hPa")
        print(f"  Timestamp  : {timestamp_text}")

        # Assertions
        assert temp_text != "--" and float(temp_text) > -40, f"Invalid temperature: {temp_text}"
        assert humidity_text != "--" and float(humidity_text) >= 0, f"Invalid humidity: {humidity_text}"
        assert pressure_text != "--" and float(pressure_text) > 500, f"Invalid pressure: {pressure_text}"
        assert node_text == "1" or int(node_text) >= 1, f"Invalid node: {node_text}"

        # 4. Capture screenshot
        page.screenshot(path=screenshot_path, full_page=True)
        print(f"[Playwright] Screenshot successfully captured to: {screenshot_path}")

        browser.close()
        print("[Playwright] UI Verification Test: PASSED ✅\n")
        return {
            "temp": float(temp_text),
            "humidity": float(humidity_text),
            "pressure": float(pressure_text),
            "node": int(node_text),
            "timestamp": timestamp_text,
            "screenshot": screenshot_path
        }

if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000/dashboard"
    try:
        run_dashboard_ui_test(url)
    except Exception as e:
        print(f"[Playwright] Test FAILED ❌: {e}", file=sys.stderr)
        sys.exit(1)
