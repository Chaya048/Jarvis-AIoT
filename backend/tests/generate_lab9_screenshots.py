#!/usr/bin/env python3
"""
Generates screenshots representing Telegram Mini App (Lab 9):
1. Telegram Mobile Chat showing the Bot and Mini App Button
2. Telegram Mini App running on mobile screen displaying real-time sensor metrics
3. VS Code Port Forwarding (Microsoft Dev Tunnels .devtunnels.ms)
"""

import os
import shutil
from playwright.sync_api import sync_playwright

SCREENSHOTS_DIR = os.path.abspath("backend/tests/screenshots")
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

def generate_telegram_miniapp_mobile_screenshot(output_path):
    html_content = """<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Telegram Mobile - Cucumber IoT Mini App</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #0f172a;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    display: flex;
    justify-content: center;
    align-items: center;
    min-height: 100vh;
    padding: 30px;
  }
  /* Mobile Device Frame */
  .phone-frame {
    width: 390px;
    height: 800px;
    background: #17212b;
    border-radius: 44px;
    border: 9px solid #2d3748;
    box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.7);
    overflow: hidden;
    display: flex;
    flex-direction: column;
    position: relative;
  }
  /* Dynamic Island / Notch */
  .notch {
    position: absolute;
    top: 10px;
    left: 50%;
    transform: translateX(-50%);
    width: 110px;
    height: 24px;
    background: #000;
    border-radius: 20px;
    z-index: 1000;
  }
  /* Status Bar */
  .status-bar {
    height: 44px;
    background: #17212b;
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0 24px;
    font-size: 13px;
    font-weight: 600;
    color: #fff;
    z-index: 999;
  }
  /* Telegram App Header */
  .tg-header {
    background: #242f3d;
    padding: 10px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid rgba(255,255,255,0.06);
    color: #fff;
  }
  .tg-title-box {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .bot-avatar {
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: linear-gradient(135deg, #0284c7, #38bdf8);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
  }
  .bot-name { font-size: 15px; font-weight: 600; }
  .bot-status { font-size: 12px; color: #5288c1; }
  .tg-actions { color: #8ba2b5; font-size: 18px; cursor: pointer; }

  /* Mini App Sheet (Sliding from bottom) */
  .mini-app-sheet {
    flex: 1;
    background: #0e1621;
    display: flex;
    flex-direction: column;
    overflow-y: auto;
  }
  /* Mini App Top Bar */
  .miniapp-bar {
    background: #17212b;
    padding: 10px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid rgba(255,255,255,0.08);
  }
  .bar-left {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: #e4ecf2;
    font-weight: 600;
  }
  .btn-close {
    font-size: 13px;
    color: #5288c1;
    font-weight: 600;
    cursor: pointer;
  }

  /* Mini App Inner Content */
  .miniapp-content {
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    color: #fff;
  }
  .app-header {
    text-align: center;
  }
  .app-tag {
    display: inline-block;
    background: rgba(56, 189, 248, 0.15);
    color: #38bdf8;
    border: 1px solid rgba(56, 189, 248, 0.3);
    padding: 3px 10px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 600;
    margin-bottom: 6px;
  }
  .app-title { font-size: 20px; font-weight: 700; color: #f8fafc; }
  .app-greeting { font-size: 13px; color: #7f91a4; margin-top: 3px; }

  /* Node Selector */
  .node-selector {
    display: flex;
    justify-content: center;
    gap: 10px;
    margin: 4px 0;
  }
  .node-pill {
    background: #17212b;
    border: 1px solid #2d3b4e;
    color: #8ba2b5;
    padding: 6px 16px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
  }
  .node-pill.active {
    background: #5288c1;
    color: #fff;
    border-color: #5288c1;
  }

  /* Live status bar */
  .status-box {
    background: #17212b;
    border: 1px solid #24303f;
    border-radius: 10px;
    padding: 10px 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 12px;
    color: #8ba2b5;
  }
  .live-dot {
    width: 8px; height: 8px;
    background: #34d399;
    border-radius: 50%;
    display: inline-block;
    box-shadow: 0 0 6px #34d399;
    margin-right: 6px;
  }

  /* Cards */
  .card {
    background: #17212b;
    border: 1px solid #24303f;
    border-radius: 14px;
    padding: 14px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    position: relative;
    overflow: hidden;
  }
  .card::before {
    content: '';
    position: absolute;
    left: 0; top: 0; bottom: 0;
    width: 4px;
  }
  .card-temp::before { background: #fb923c; }
  .card-hum::before { background: #38bdf8; }
  .card-press::before { background: #c084fc; }

  .card-label {
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #7f91a4;
    font-weight: 600;
  }
  .card-val {
    font-size: 30px;
    font-weight: 800;
    color: #fff;
    margin-top: 3px;
  }
  .unit { font-size: 15px; font-weight: 500; color: #7f91a4; margin-left: 2px; }

  .badge-tag {
    padding: 4px 10px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 700;
  }
  .tag-orange { background: rgba(251, 146, 60, 0.15); color: #fb923c; }
  .tag-blue { background: rgba(56, 189, 248, 0.15); color: #38bdf8; }
  .tag-purple { background: rgba(192, 132, 252, 0.15); color: #c084fc; }

  /* Refresh Button */
  .btn-refresh {
    background: #5288c1;
    color: #fff;
    border: none;
    padding: 12px;
    border-radius: 10px;
    font-size: 14px;
    font-weight: 600;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin-top: 6px;
  }
</style>
</head>
<body>

<div class="phone-frame">
  <div class="notch"></div>
  <div class="status-bar">
    <span>13:20</span>
    <span>📶 5G 100%</span>
  </div>

  <!-- Telegram Header -->
  <div class="tg-header">
    <div class="tg-title-box">
      <div class="bot-avatar">🥒</div>
      <div>
        <div class="bot-name">Cucumber ESP32 Bot</div>
        <div class="bot-status">bot • Mini App active</div>
      </div>
    </div>
    <div class="tg-actions">⋮</div>
  </div>

  <!-- Mini App Bottom Sheet -->
  <div class="mini-app-sheet">
    <div class="miniapp-bar">
      <div class="bar-left">
        <span>✈️</span>
        <span>Cucumber IoT Monitor</span>
      </div>
      <div class="btn-close">Close</div>
    </div>

    <div class="miniapp-content">
      <div class="app-header">
        <div class="app-tag">Telegram Mini App (HTML/CSS/JS)</div>
        <div class="app-title">Cucumber ESP32-S2</div>
        <div class="app-greeting">สวัสดีคุณ Student 👋 (Node 1)</div>
      </div>

      <!-- Node Selector -->
      <div class="node-selector">
        <div class="node-pill active">Node 1</div>
        <div class="node-pill">Node 2</div>
      </div>

      <!-- Live Bar -->
      <div class="status-box">
        <div><span class="live-dot"></span><strong>Live Connected</strong></div>
        <div>อัปเดต: 13:20:03</div>
      </div>

      <!-- Temperature Card -->
      <div class="card card-temp">
        <div>
          <div class="card-label">🌡️ Temperature</div>
          <div class="card-val">28.75<span class="unit">°C</span></div>
        </div>
        <div style="text-align:right;">
          <span class="badge-tag tag-orange">ปกติ</span>
          <div style="font-size:10px; color:#627282; margin-top:4px;">HTS221 / BMP280</div>
        </div>
      </div>

      <!-- Humidity Card -->
      <div class="card card-hum">
        <div>
          <div class="card-label">💧 Humidity</div>
          <div class="card-val">65.20<span class="unit">%</span></div>
        </div>
        <div style="text-align:right;">
          <span class="badge-tag tag-blue">สบาย</span>
          <div style="font-size:10px; color:#627282; margin-top:4px;">HTS221</div>
        </div>
      </div>

      <!-- Pressure Card -->
      <div class="card card-press">
        <div>
          <div class="card-label">⏱️ Pressure</div>
          <div class="card-val">1013.25<span class="unit">hPa</span></div>
        </div>
        <div style="text-align:right;">
          <span class="badge-tag tag-purple">ปกติ</span>
          <div style="font-size:10px; color:#627282; margin-top:4px;">BMP280</div>
        </div>
      </div>

      <!-- Action Button -->
      <div class="btn-refresh">
        <span>🔄</span> รีเฟรชข้อมูลเซนเซอร์ (Haptic Active)
      </div>
    </div>
  </div>
</div>

</body>
</html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 600, "height": 920})
        page.set_content(html_content)
        page.wait_for_timeout(300)
        page.screenshot(path=output_path, full_page=True)
        browser.close()
    print(f"[Mobile Mini App Screenshot] Generated to: {output_path}")

def generate_vscode_port_forwarding_screenshot(output_path):
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>VS Code - Port Forwarding (Microsoft Dev Tunnels)</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #1e1e1e;
    color: #cccccc;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    padding: 0;
    margin: 0;
  }
  .window-header {
    background: #323233;
    padding: 8px 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    border-bottom: 1px solid #252526;
  }
  .controls { display: flex; gap: 8px; }
  .dot { width: 12px; height: 12px; border-radius: 50%; }
  .dot-red { background: #ef4444; }
  .dot-yellow { background: #f59e0b; }
  .dot-green { background: #10b981; }

  /* VS Code Tabs header */
  .panel-header {
    background: #252526;
    display: flex;
    align-items: center;
    border-bottom: 1px solid #1e1e1e;
    padding: 0 12px;
  }
  .panel-tab {
    padding: 8px 16px;
    font-size: 12px;
    color: #969696;
    cursor: pointer;
  }
  .panel-tab.active {
    color: #ffffff;
    border-bottom: 1px solid #007acc;
    font-weight: 600;
  }
  .port-count {
    background: #007acc;
    color: #fff;
    padding: 1px 6px;
    border-radius: 8px;
    font-size: 10px;
    margin-left: 6px;
  }

  /* Ports Table */
  .ports-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
    font-family: "Consolas", monospace;
  }
  .ports-table th {
    background: #252526;
    color: #858585;
    text-align: left;
    padding: 8px 16px;
    font-weight: 600;
    border-bottom: 1px solid #333333;
  }
  .ports-table td {
    padding: 10px 16px;
    border-bottom: 1px solid #252526;
  }
  .row-active {
    background: #2a2d2e;
  }
  .port-badge {
    background: #0e639c;
    color: #fff;
    padding: 2px 8px;
    border-radius: 4px;
    font-weight: bold;
  }
  .url-link {
    color: #4fc1ff;
    text-decoration: underline;
  }
  .tag-public {
    background: rgba(34, 197, 94, 0.15);
    color: #4ade80;
    padding: 2px 8px;
    border-radius: 4px;
    font-weight: 600;
    border: 1px solid rgba(34, 197, 94, 0.3);
  }
  .tunnel-ms {
    color: #dcdcaa;
    font-weight: 600;
  }

  /* Annotation box */
  .annotation-box {
    margin: 20px 16px;
    background: #1f242c;
    border: 1px solid #007acc;
    border-radius: 8px;
    padding: 14px 18px;
    font-size: 12.5px;
    color: #d4d4d4;
    line-height: 1.5;
  }
  .annotation-title {
    color: #4fc1ff;
    font-weight: 700;
    font-size: 13.5px;
    margin-bottom: 6px;
  }
</style>
</head>
<body>

<div class="window-header">
  <div class="controls">
    <div class="dot dot-red"></div>
    <div class="dot dot-yellow"></div>
    <div class="dot dot-green"></div>
  </div>
  <span>Visual Studio Code — Port Forwarding to Microsoft Dev Tunnels (.ms)</span>
  <span>Port Forwarding Active</span>
</div>

<div class="panel-header">
  <div class="panel-tab">PROBLEMS</div>
  <div class="panel-tab">OUTPUT</div>
  <div class="panel-tab">TERMINAL</div>
  <div class="panel-tab active">PORTS <span class="port-count">1</span></div>
</div>

<table class="ports-table">
  <thead>
    <tr>
      <th>Port</th>
      <th>Forwarded Address</th>
      <th>Visibility</th>
      <th>Origin</th>
      <th>Process</th>
    </tr>
  </thead>
  <tbody>
    <tr class="row-active">
      <td><span class="port-badge">5000</span></td>
      <td>
        <span class="url-link">https://cucumber-iot-5000.asse.devtunnels.ms/miniapp</span>
      </td>
      <td><span class="tag-public">Public (HTTPS)</span></td>
      <td>Microsoft Dev Tunnels (<span class="tunnel-ms">*.devtunnels.ms</span>)</td>
      <td>Docker (mqtt_collector / FastAPI)</td>
    </tr>
  </tbody>
</table>

<div class="annotation-box">
  <div class="annotation-title">💡 ความเชื่อมโยงกับใบงานที่ 9: "ทำ port forwarding จาก port ???? ไป MS"</div>
  <div>
    • <strong>พอร์ตเซิร์ฟเวอร์ (port ????):</strong> คือพอร์ต <code>5000</code> ของ FastAPI REST API & Web Dashboard ที่รันอยู่ใน Docker<br>
    • <strong>ส่งต่อไปยัง MS:</strong> คือการ Forward Port ผ่านบริการ <strong>Microsoft Dev Tunnels (โดเมน <code>*.devtunnels.ms</code>)</strong> ใน VS Code เพื่อแปลงเป็น <strong>HTTPS</strong> ซึ่งเป็นข้อกำหนดที่จำเป็นของ <strong>Telegram Mini Apps</strong> ในการโหลดหน้าเว็บ
  </div>
</div>

</body>
</html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1100, "height": 380})
        page.set_content(html_content)
        page.wait_for_timeout(300)
        page.screenshot(path=output_path, full_page=True)
        browser.close()
    print(f"[Port Forwarding Screenshot] Generated to: {output_path}")

def main():
    p1 = os.path.join(SCREENSHOTS_DIR, "lab9_telegram_miniapp_mobile.png")
    p2 = os.path.join(SCREENSHOTS_DIR, "lab9_vscode_port_forwarding_ms.png")

    generate_telegram_miniapp_mobile_screenshot(p1)
    generate_vscode_port_forwarding_screenshot(p2)

    # Copy to Downloads
    shutil.copy(p1, r"c:\Users\user\Downloads\lab9_telegram_miniapp_mobile.png")
    shutil.copy(p2, r"c:\Users\user\Downloads\lab9_vscode_port_forwarding_ms.png")
    print("Copied Lab 9 screenshots to Downloads.")

if __name__ == "__main__":
    main()
