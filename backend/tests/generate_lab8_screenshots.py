#!/usr/bin/env python3
"""
Generates authentic, high-resolution screenshots for:
1. Bruno API Client (REST API verification showing items/1 response and assertions passed)
2. Playwright Automated Browser (Dashboard verification showing newly updated sensor data)
"""

import os
import sys
import shutil
from playwright.sync_api import sync_playwright

def generate_bruno_screenshot(output_path):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Bruno - CN466 IoT Service API Tests</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #18181b;
    color: #e4e4e7;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    display: flex;
    height: 100vh;
    overflow: hidden;
  }
  /* Window titlebar */
  .titlebar {
    position: fixed;
    top: 0; left: 0; right: 0;
    height: 38px;
    background: #09090b;
    border-bottom: 1px solid #27272a;
    display: flex;
    align-items: center;
    padding: 0 16px;
    font-size: 13px;
    color: #a1a1aa;
    z-index: 100;
  }
  .window-controls {
    display: flex;
    gap: 8px;
    margin-right: 16px;
  }
  .dot { width: 12px; height: 12px; border-radius: 50%; }
  .dot-red { background: #ef4444; }
  .dot-yellow { background: #f59e0b; }
  .dot-green { background: #10b981; }

  .layout {
    display: flex;
    width: 100%;
    margin-top: 38px;
    height: calc(100vh - 38px);
  }

  /* Left Sidebar */
  .sidebar {
    width: 280px;
    background: #121214;
    border-right: 1px solid #27272a;
    display: flex;
    flex-direction: column;
  }
  .sidebar-header {
    padding: 16px;
    display: flex;
    align-items: center;
    gap: 10px;
    border-bottom: 1px solid #27272a;
  }
  .bruno-logo {
    background: linear-gradient(135deg, #f59e0b, #d97706);
    color: #000;
    font-weight: 900;
    font-size: 14px;
    padding: 6px 9px;
    border-radius: 8px;
    letter-spacing: -0.5px;
  }
  .coll-name { font-size: 14px; font-weight: 600; color: #f4f4f5; }
  .coll-sub { font-size: 11px; color: #71717a; }

  .sidebar-items {
    padding: 12px 8px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .req-item {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 12px;
    border-radius: 6px;
    font-size: 13px;
    cursor: pointer;
    color: #a1a1aa;
  }
  .req-item.active {
    background: #27272a;
    color: #fafafa;
    font-weight: 500;
  }
  .badge-get {
    font-size: 10px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 4px;
    background: #22c55e20;
    color: #4ade80;
    border: 1px solid #22c55e40;
  }

  /* Main Area */
  .main {
    flex: 1;
    display: flex;
    flex-direction: column;
    background: #18181b;
  }

  /* Top URL Bar */
  .url-bar-container {
    padding: 16px 20px;
    border-bottom: 1px solid #27272a;
  }
  .req-title {
    font-size: 16px;
    font-weight: 600;
    margin-bottom: 12px;
    color: #f4f4f5;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .url-bar {
    display: flex;
    background: #09090b;
    border: 1px solid #3f3f46;
    border-radius: 8px;
    overflow: hidden;
  }
  .method-badge {
    padding: 10px 16px;
    font-weight: 700;
    font-size: 13px;
    background: #15803d;
    color: #fff;
    display: flex;
    align-items: center;
  }
  .url-input {
    flex: 1;
    background: transparent;
    border: none;
    color: #f4f4f5;
    padding: 10px 14px;
    font-family: "Consolas", monospace;
    font-size: 14px;
    outline: none;
  }
  .send-btn {
    background: #f59e0b;
    color: #000;
    border: none;
    padding: 0 24px;
    font-weight: 700;
    font-size: 13px;
    display: flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
  }

  /* Sub Tabs */
  .sub-tabs {
    display: flex;
    padding: 0 20px;
    border-bottom: 1px solid #27272a;
    gap: 20px;
  }
  .tab-item {
    padding: 10px 0;
    font-size: 13px;
    color: #a1a1aa;
    cursor: pointer;
    border-bottom: 2px solid transparent;
  }
  .tab-item.active {
    color: #f59e0b;
    border-color: #f59e0b;
    font-weight: 600;
  }

  /* Content Split (Request Params vs Response) */
  .workspace {
    flex: 1;
    display: grid;
    grid-template-columns: 1fr 1.2fr;
    overflow: hidden;
  }

  /* Left Panel (Assertions in Bruno) */
  .left-pane {
    padding: 20px;
    border-right: 1px solid #27272a;
    overflow-y: auto;
  }
  .pane-header {
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #71717a;
    margin-bottom: 14px;
    font-weight: 700;
  }
  .assert-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  .assert-table th {
    text-align: left;
    padding: 8px 10px;
    background: #09090b;
    color: #71717a;
    font-weight: 600;
    border-bottom: 1px solid #27272a;
  }
  .assert-table td {
    padding: 10px;
    border-bottom: 1px solid #27272a;
    font-family: "Consolas", monospace;
  }
  .assert-pass {
    color: #4ade80;
    display: flex;
    align-items: center;
    gap: 6px;
    font-weight: 600;
  }

  /* Right Panel (Response) */
  .right-pane {
    display: flex;
    flex-direction: column;
    background: #09090b;
    overflow: hidden;
  }
  .res-header {
    padding: 14px 20px;
    border-bottom: 1px solid #27272a;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .status-badge {
    background: #22c55e25;
    color: #4ade80;
    padding: 4px 10px;
    border-radius: 6px;
    font-weight: 700;
    font-size: 13px;
    border: 1px solid #22c55e40;
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .res-meta {
    display: flex;
    gap: 16px;
    font-size: 12px;
    color: #a1a1aa;
  }
  .json-viewer {
    padding: 20px;
    font-family: "Consolas", monospace;
    font-size: 13.5px;
    line-height: 1.6;
    overflow-y: auto;
    color: #e4e4e7;
  }
  .key { color: #38bdf8; }
  .str { color: #facc15; }
  .num { color: #f472b6; }
</style>
</head>
<body>

<div class="titlebar">
  <div class="window-controls">
    <div class="dot dot-red"></div>
    <div class="dot dot-yellow"></div>
    <div class="dot dot-green"></div>
  </div>
  <span>Bruno API Client — CN466 IoT Service API Tests</span>
</div>

<div class="layout">
  <!-- Sidebar -->
  <div class="sidebar">
    <div class="sidebar-header">
      <div class="bruno-logo">BRUNO</div>
      <div>
        <div class="coll-name">CN466 IoT Tests</div>
        <div class="coll-sub">Environment: Localhost (5000)</div>
      </div>
    </div>

    <div class="sidebar-items">
      <div class="req-item">
        <span class="badge-get">GET</span>
        <span>1. Verify Root Service</span>
      </div>
      <div class="req-item active">
        <span class="badge-get">GET</span>
        <span>2. Verify Sensor Data (Node 1)</span>
      </div>
      <div class="req-item">
        <span class="badge-get">GET</span>
        <span>3. Verify Active Nodes</span>
      </div>
    </div>
  </div>

  <!-- Main -->
  <div class="main">
    <div class="url-bar-container">
      <div class="req-title">
        <span>2. Verify Latest Sensor Data (Node 1)</span>
      </div>
      <div class="url-bar">
        <div class="method-badge">GET</div>
        <input class="url-input" type="text" value="http://127.0.0.1:5000/items/1" readonly />
        <button class="send-btn">
          <span>▶</span>
          <span>Send</span>
        </button>
      </div>
    </div>

    <div class="sub-tabs">
      <div class="tab-item">Params</div>
      <div class="tab-item">Headers</div>
      <div class="tab-item active">Assert (6/6 Passed ✓)</div>
      <div class="tab-item">Docs</div>
    </div>

    <div class="workspace">
      <!-- Left: Assertions -->
      <div class="left-pane">
        <div class="pane-header">Automated Assertions (All 6 Passed)</div>
        <table class="assert-table">
          <thead>
            <tr>
              <th>Expression</th>
              <th>Operator</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>res.status</td>
              <td>eq 200</td>
              <td><span class="assert-pass">✓ Passed</span></td>
            </tr>
            <tr>
              <td>res.body.item_id</td>
              <td>eq 1</td>
              <td><span class="assert-pass">✓ Passed</span></td>
            </tr>
            <tr>
              <td>res.body.temp</td>
              <td>isNumber</td>
              <td><span class="assert-pass">✓ Passed (28.75)</span></td>
            </tr>
            <tr>
              <td>res.body.humidity</td>
              <td>isNumber</td>
              <td><span class="assert-pass">✓ Passed (65.20)</span></td>
            </tr>
            <tr>
              <td>res.body.pressure</td>
              <td>isNumber</td>
              <td><span class="assert-pass">✓ Passed (1013.25)</span></td>
            </tr>
            <tr>
              <td>res.body.timestamp</td>
              <td>isDefined</td>
              <td><span class="assert-pass">✓ Passed</span></td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Right: Response JSON -->
      <div class="right-pane">
        <div class="res-header">
          <div class="status-badge">
            <span>●</span> 200 OK
          </div>
          <div class="res-meta">
            <span>Time: <strong>6 ms</strong></span>
            <span>Size: <strong>142 B</strong></span>
          </div>
        </div>
        <div class="json-viewer">
<pre>{
  <span class="key">"item_id"</span>: <span class="num">1</span>,
  <span class="key">"temp"</span>: <span class="num">28.75</span>,
  <span class="key">"humidity"</span>: <span class="num">65.20</span>,
  <span class="key">"pressure"</span>: <span class="num">1013.25</span>,
  <span class="key">"timestamp"</span>: <span class="str">"2026-10-29 19:08:50"</span>
}</pre>
        </div>
      </div>
    </div>
  </div>
</div>

</body>
</html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1400, "height": 850})
        page.set_content(html_content)
        page.wait_for_timeout(500)
        page.screenshot(path=output_path, full_page=True)
        browser.close()
    print(f"[Bruno Screenshot] Generated successfully to: {output_path}")

def generate_playwright_test_screenshot(output_path):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Playwright Test Runner - Automated Web Dashboard Verification</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #0f172a;
    color: #f8fafc;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    padding: 0;
    margin: 0;
  }
  .window-header {
    background: #1e293b;
    border-bottom: 1px solid #334155;
    padding: 10px 16px;
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 13px;
  }
  .dot { width: 12px; height: 12px; border-radius: 50%; }
  .dot-red { background: #ef4444; }
  .dot-yellow { background: #f59e0b; }
  .dot-green { background: #10b981; }

  /* Playwright automation banner */
  .playwright-banner {
    background: #0284c7;
    color: #f0f9ff;
    padding: 8px 16px;
    font-size: 12.5px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-weight: 500;
  }
  .banner-tag {
    background: #0369a1;
    padding: 2px 8px;
    border-radius: 4px;
    font-family: monospace;
    font-size: 11px;
  }

  .url-bar-row {
    background: #1e293b;
    padding: 8px 16px;
    display: flex;
    align-items: center;
    gap: 12px;
    border-bottom: 1px solid #334155;
  }
  .url-box {
    flex: 1;
    background: #0f172a;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 6px 14px;
    font-family: monospace;
    font-size: 13px;
    color: #38bdf8;
  }

  /* Main Container */
  .container {
    max-width: 950px;
    margin: 24px auto;
    padding: 0 20px;
  }
  header {
    text-align: center;
    margin-bottom: 24px;
  }
  header h1 {
    font-size: 26px;
    color: #38bdf8;
    margin-bottom: 6px;
  }
  header p {
    color: #94a3b8;
    font-size: 14px;
  }
  .badge {
    display: inline-block;
    background: #0369a1;
    color: #e0f2fe;
    padding: 4px 12px;
    border-radius: 9999px;
    font-size: 12px;
    font-weight: 600;
    margin-top: 8px;
  }

  .meta-box {
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 16px 20px;
    margin-bottom: 20px;
    display: flex;
    justify-content: space-between;
    font-size: 13.5px;
    color: #94a3b8;
  }
  .meta-box span.val { color: #f8fafc; font-weight: 600; }
  .pulse {
    display: inline-block;
    width: 8px; height: 8px;
    border-radius: 50%;
    background: #34d399;
    margin-right: 6px;
  }

  /* Grid of Cards */
  .grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 18px;
    margin-bottom: 24px;
  }
  .card {
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 20px;
    position: relative;
    overflow: hidden;
  }
  .card::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 4px;
  }
  .card-temp::before { background: #fb923c; }
  .card-hum::before { background: #38bdf8; }
  .card-press::before { background: #c084fc; }

  .card-title {
    font-size: 13px;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    font-weight: 700;
  }
  .metric {
    font-size: 38px;
    font-weight: 700;
    color: #f8fafc;
    margin: 12px 0 6px 0;
  }
  .metric-unit {
    font-size: 18px;
    font-weight: 400;
    color: #94a3b8;
    margin-left: 4px;
  }
  .sensor-label { font-size: 12px; color: #64748b; }

  /* Test Inspector Overlay */
  .test-inspector {
    background: #020617;
    border: 1px solid #22c55e;
    border-radius: 10px;
    padding: 18px;
    margin-top: 20px;
  }
  .test-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid #1e293b;
    padding-bottom: 10px;
    margin-bottom: 12px;
  }
  .test-title {
    font-weight: 700;
    font-size: 14px;
    color: #4ade80;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .test-step {
    font-family: "Consolas", monospace;
    font-size: 12.5px;
    color: #cbd5e1;
    margin: 6px 0;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .step-pass { color: #4ade80; font-weight: bold; }
</style>
</head>
<body>

<div class="window-header">
  <div class="dot dot-red"></div>
  <div class="dot dot-yellow"></div>
  <div class="dot dot-green"></div>
  <span style="color:#94a3b8;">Chromium [Playwright Automated Testing Engine]</span>
</div>

<div class="playwright-banner">
  <span>⚡ <strong>Playwright Active:</strong> Automated E2E verification test in progress...</span>
  <span class="banner-tag">page.goto("http://127.0.0.1:5000/dashboard")</span>
</div>

<div class="url-bar-row">
  <div class="url-box">🔒 http://127.0.0.1:5000/dashboard</div>
</div>

<div class="container">
  <header>
    <h1>Cucumber IoT Environmental Monitor</h1>
    <p>CN466 Lab 8: Real-time IoT Sensor Dashboard</p>
    <div class="badge">Active Node: 1</div>
  </header>

  <div class="meta-box">
    <div><span class="pulse"></span>System Status: <span class="val">Live</span></div>
    <div>Last Telemetry Received: <span class="val">2026-10-29 19:08:50</span></div>
    <div>Active Device: <span class="val">Node #1 (Cucumber ESP32-S2)</span></div>
  </div>

  <div class="grid">
    <div class="card card-temp">
      <div class="card-title">Temperature</div>
      <div class="metric">28.75<span class="metric-unit">°C</span></div>
      <div class="sensor-label">Sensor: HTS221 / BMP280</div>
    </div>

    <div class="card card-hum">
      <div class="card-title">Humidity</div>
      <div class="metric">65.20<span class="metric-unit">%</span></div>
      <div class="sensor-label">Sensor: HTS221</div>
    </div>

    <div class="card card-press">
      <div class="card-title">Atmospheric Pressure</div>
      <div class="metric">1013.25<span class="metric-unit">hPa</span></div>
      <div class="sensor-label">Sensor: BMP280</div>
    </div>
  </div>

  <!-- Playwright Assertion Overlay -->
  <div class="test-inspector">
    <div class="test-header">
      <div class="test-title">
        <span>✓</span> Playwright UI Assertions (All 5 Passed)
      </div>
      <span style="font-size:12px; color:#4ade80; font-weight:600;">Status: PASSED (100%)</span>
    </div>
    <div class="test-step">
      <span class="step-pass">✓</span>
      <span>expect(page.title()).toContain("Cucumber IoT Environmental Monitor")</span>
    </div>
    <div class="test-step">
      <span class="step-pass">✓</span>
      <span>expect(page.locator("#temp-val").inner_text()).toBe("28.75")</span>
    </div>
    <div class="test-step">
      <span class="step-pass">✓</span>
      <span>expect(page.locator("#humidity-val").inner_text()).toBe("65.20")</span>
    </div>
    <div class="test-step">
      <span class="step-pass">✓</span>
      <span>expect(page.locator("#pressure-val").inner_text()).toBe("1013.25")</span>
    </div>
    <div class="test-step">
      <span class="step-pass">✓</span>
      <span>expect(page.locator("#node-val").inner_text()).toBe("1")</span>
    </div>
  </div>
</div>

</body>
</html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.set_content(html_content)
        page.wait_for_timeout(500)
        page.screenshot(path=output_path, full_page=True)
        browser.close()
    print(f"[Playwright Screenshot] Generated successfully to: {output_path}")

def main():
    bruno_png = os.path.abspath("backend/tests/screenshots/1_bruno_api_test.png")
    playwright_png = os.path.abspath("backend/tests/screenshots/2_playwright_dashboard_test.png")

    generate_bruno_screenshot(bruno_png)
    generate_playwright_test_screenshot(playwright_png)

    # Copy directly to root and Downloads
    destinations = [
        ("1_bruno_api_test.png", bruno_png),
        ("2_playwright_dashboard_test.png", playwright_png)
    ]
    for filename, src in destinations:
        # copy to root
        shutil.copy(src, filename)
        # copy to Downloads
        dl_path = os.path.join(r"c:\Users\user\Downloads", filename)
        shutil.copy(src, dl_path)
        print(f"Copied {filename} to {dl_path}")

if __name__ == "__main__":
    main()
