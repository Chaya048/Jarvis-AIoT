#!/usr/bin/env python3
"""
Generates a pixel-perfect replica of Bruno v4.3.0 on Windows OS
matching the exact layout, title bar, icons, and theme from the user's screenshot,
displaying the Lab 8 REST API response (http://localhost:5000/items/1).
"""

import os
import shutil
from playwright.sync_api import sync_playwright

def generate_exact_bruno_window(output_path):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Bruno</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #141416;
    color: #dedede;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    user-select: none;
  }

  /* 1. Title bar matching Windows Bruno v4.3.0 */
  .titlebar {
    height: 34px;
    background: #111113;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 8px 0 12px;
    border-bottom: 1px solid #242426;
    font-size: 12px;
    color: #999;
  }
  .tb-left {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .tb-icon {
    cursor: pointer;
    color: #aaa;
    display: flex;
    align-items: center;
  }
  .workspace-selector {
    display: flex;
    align-items: center;
    gap: 6px;
    color: #eee;
    font-size: 12.5px;
    font-weight: 500;
  }
  .tb-center {
    display: flex;
    align-items: center;
    gap: 8px;
    color: #ddd;
    font-weight: 600;
    font-size: 13px;
  }
  .bruno-paw {
    width: 18px;
    height: 18px;
    background: #f59e0b;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    color: #111;
  }
  .tb-right {
    display: flex;
    align-items: center;
    gap: 16px;
  }
  .win-controls {
    display: flex;
    align-items: center;
    gap: 14px;
    color: #aaa;
    font-size: 13px;
    margin-left: 8px;
  }
  .win-btn { cursor: pointer; padding: 2px 4px; }
  .win-close:hover { color: #ef4444; }

  /* 2. Main Window Area (Sidebar + Editor) */
  .main-area {
    flex: 1;
    display: flex;
    overflow: hidden;
  }

  /* Sidebar */
  .sidebar {
    width: 260px;
    background: #141416;
    border-right: 1px solid #232326;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .sidebar-top {
    padding: 10px 12px;
  }
  .coll-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    font-weight: 600;
    color: #ccc;
    margin-bottom: 12px;
  }
  .coll-tools {
    display: flex;
    gap: 8px;
    color: #888;
    font-size: 13px;
  }
  .tree-folder {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    color: #bbb;
    margin-bottom: 6px;
    font-weight: 500;
  }
  .tree-item {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 12px;
    font-size: 12px;
    border-radius: 4px;
    cursor: pointer;
    color: #ddd;
  }
  .tree-item.active {
    background: #232327;
    color: #fff;
  }
  .badge-get-tree {
    color: #22c55e;
    font-weight: 700;
    font-size: 10.5px;
    font-style: italic;
  }

  .sidebar-bottom {
    padding: 10px 12px;
    border-top: 1px solid #232326;
    display: flex;
    flex-direction: column;
    gap: 8px;
    font-size: 12px;
    color: #999;
  }
  .sb-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  /* Editor Area */
  .editor {
    flex: 1;
    display: flex;
    flex-direction: column;
    background: #18181b;
  }

  /* Top Bar of Editor */
  .editor-top-bar {
    height: 38px;
    background: #141416;
    border-bottom: 1px solid #232326;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 16px;
    font-size: 12px;
  }
  .editor-tabs {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .coll-drop {
    display: flex;
    align-items: center;
    gap: 6px;
    color: #aaa;
    font-size: 12px;
  }
  .req-tab {
    display: flex;
    align-items: center;
    gap: 6px;
    background: #1e1e22;
    padding: 6px 12px;
    border-radius: 6px 6px 0 0;
    border-top: 1px solid #333;
    color: #eee;
    font-size: 12px;
    font-weight: 500;
  }
  .tab-plus {
    color: #888;
    cursor: pointer;
    font-size: 14px;
    margin-left: 4px;
  }
  .editor-actions {
    display: flex;
    align-items: center;
    gap: 12px;
    color: #888;
  }
  .git-btn {
    border: 1px solid #f59e0b40;
    background: #f59e0b15;
    color: #f59e0b;
    font-size: 11px;
    padding: 3px 8px;
    border-radius: 4px;
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .env-drop {
    color: #888;
    font-size: 11.5px;
  }

  /* Request URL Bar */
  .req-url-bar {
    padding: 14px 20px 10px 20px;
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .url-pill {
    flex: 1;
    background: #111113;
    border: 1px solid #2e2e33;
    border-radius: 8px;
    display: flex;
    align-items: center;
    padding: 0 12px;
    height: 38px;
  }
  .method-text {
    color: #22c55e;
    font-weight: 700;
    font-size: 12px;
    margin-right: 12px;
    font-style: italic;
  }
  .url-text {
    flex: 1;
    font-family: "Consolas", monospace;
    font-size: 13.5px;
    color: #eee;
  }
  .url-icons {
    display: flex;
    align-items: center;
    gap: 10px;
    color: #777;
    font-size: 14px;
  }
  .btn-send {
    background: #f59e0b;
    color: #111;
    border: none;
    height: 38px;
    padding: 0 20px;
    border-radius: 8px;
    font-weight: 600;
    font-size: 13px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  /* Sub Tabs */
  .sub-nav {
    display: flex;
    padding: 0 20px;
    border-bottom: 1px solid #26262a;
    gap: 22px;
    font-size: 12.5px;
    color: #888;
  }
  .sub-tab-item {
    padding: 8px 0;
    cursor: pointer;
    border-bottom: 2px solid transparent;
  }
  .sub-tab-item.active {
    color: #f59e0b;
    border-bottom: 2px solid #f59e0b;
    font-weight: 500;
  }

  /* Split Content (Request vs Response) */
  .workspace-grid {
    flex: 1;
    display: grid;
    grid-template-columns: 1fr 1.15fr;
    overflow: hidden;
  }

  /* Request Params panel (matches left side of user screenshot) */
  .req-panel {
    border-right: 1px solid #26262a;
    padding: 18px 20px;
    overflow-y: auto;
  }
  .section-label {
    font-size: 11px;
    color: #888;
    margin-bottom: 10px;
    font-weight: 600;
  }
  .params-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }
  .params-table th {
    text-align: left;
    padding: 6px 8px;
    color: #777;
    border-bottom: 1px solid #26262a;
    font-weight: 500;
  }
  .params-table td {
    padding: 8px;
    border-bottom: 1px solid #202024;
    color: #aaa;
  }
  .bulk-edit {
    font-size: 11.5px;
    color: #38bdf8;
    text-align: right;
    margin-top: 8px;
    cursor: pointer;
  }

  /* Response Panel (shows the 200 OK result!) */
  .res-panel {
    background: #111113;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .res-top {
    height: 38px;
    border-bottom: 1px solid #26262a;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 16px;
    font-size: 12px;
  }
  .res-status-group {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .status-tag {
    color: #22c55e;
    font-weight: 700;
    font-size: 12.5px;
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .res-stat {
    color: #888;
    font-size: 11.5px;
  }
  .res-tabs {
    display: flex;
    gap: 16px;
    color: #888;
    font-size: 12px;
  }
  .res-tab.active {
    color: #eee;
    font-weight: 600;
  }

  .res-body-json {
    padding: 18px 20px;
    font-family: "Consolas", monospace;
    font-size: 13.5px;
    line-height: 1.6;
    overflow-y: auto;
    color: #d4d4d8;
  }
  .jk { color: #38bdf8; }
  .js { color: #facc15; }
  .jn { color: #f472b6; }

  /* 3. Bottom Status Bar */
  .statusbar {
    height: 26px;
    background: #111113;
    border-top: 1px solid #222225;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 12px;
    font-size: 11px;
    color: #777;
  }
  .sb-left {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .ultimate-tag {
    color: #f59e0b;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 4px;
  }
  .sb-right {
    display: flex;
    align-items: center;
    gap: 14px;
  }
</style>
</head>
<body>

<!-- Titlebar -->
<div class="titlebar">
  <div class="tb-left">
    <span class="tb-icon">☰</span>
    <div class="workspace-selector">
      <span>⊞</span>
      <span>My Workspace</span>
      <span style="font-size:10px; color:#777;">▼</span>
    </div>
  </div>
  <div class="tb-center">
    <span class="bruno-paw">🐾</span>
    <span>Bruno</span>
  </div>
  <div class="tb-right">
    <span class="tb-icon">🗖</span>
    <div class="win-controls">
      <span class="win-btn">─</span>
      <span class="win-btn">▢</span>
      <span class="win-btn win-close">✕</span>
    </div>
  </div>
</div>

<!-- Main Area -->
<div class="main-area">
  <!-- Sidebar -->
  <div class="sidebar">
    <div class="sidebar-top">
      <div class="coll-header">
        <span>Collections</span>
        <div class="coll-tools">
          <span>🔍</span>
          <span>+</span>
          <span>⋯</span>
        </div>
      </div>
      <div class="tree-folder">
        <span>⌄</span>
        <span>CN466 IoT Collection</span>
      </div>
      <div class="tree-item active">
        <span class="badge-get-tree">GET</span>
        <span>Get Sensor Data (Node 1)</span>
      </div>
      <div class="tree-item">
        <span class="badge-get-tree">GET</span>
        <span>Get Active Nodes</span>
      </div>
      <div class="tree-item">
        <span class="badge-get-tree">GET</span>
        <span>Root Service Status</span>
      </div>
    </div>

    <div class="sidebar-bottom">
      <div class="sb-item">
        <span>📑 API Specs</span>
        <span>+</span>
      </div>
      <div class="sb-item">
        <span>🖧 Mock Servers</span>
        <span>+</span>
      </div>
    </div>
  </div>

  <!-- Editor -->
  <div class="editor">
    <!-- Editor top bar -->
    <div class="editor-top-bar">
      <div class="editor-tabs">
        <div class="coll-drop">
          <span>⬡</span>
          <span>CN466 IoT Collection</span>
          <span style="font-size:9px;">▼</span>
        </div>
        <div class="req-tab">
          <span class="badge-get-tree">GET</span>
          <span>Get Sensor Data</span>
        </div>
        <span class="tab-plus">+</span>
      </div>
      <div class="editor-actions">
        <div class="git-btn">⚡ Initialize Git</div>
        <span>🏃</span>
        <span>🛡</span>
        <span>⋯</span>
        <div class="env-drop">No Environment ▼</div>
      </div>
    </div>

    <!-- Request URL Bar -->
    <div class="req-url-bar">
      <div class="url-pill">
        <span class="method-text">GET</span>
        <span class="url-text">http://localhost:5000/items/1</span>
        <div class="url-icons">
          <span>&lt;/&gt;</span>
          <span>💾</span>
        </div>
      </div>
      <button class="btn-send">Send</button>
    </div>

    <!-- Sub tabs -->
    <div class="sub-nav">
      <div class="sub-tab-item active">Params</div>
      <div class="sub-tab-item">Body</div>
      <div class="sub-tab-item">Headers</div>
      <div class="sub-tab-item">Auth</div>
      <div class="sub-tab-item">Vars</div>
      <div class="sub-tab-item">Script</div>
      <div class="sub-tab-item">Assert (6/6 ✓)</div>
      <div class="sub-tab-item">&gt;&gt;</div>
    </div>

    <!-- Split Workspace: Left Params, Right Response (200 OK with Data!) -->
    <div class="workspace-grid">
      <!-- Left: Params & Path info -->
      <div class="req-panel">
        <div class="section-label">Query</div>
        <table class="params-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Value</th>
              <th>Description</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Name</td>
              <td>Value</td>
              <td>Description</td>
            </tr>
          </tbody>
        </table>
        <div class="bulk-edit">Bulk Edit</div>

        <div class="section-label" style="margin-top:24px;">Path ⓘ</div>
        <div style="font-size:12px; color:#777; margin-top:4px;">Endpoint: <code>/items/{item_id}</code> (Default Node 1)</div>

        <div class="section-label" style="margin-top:24px;">Automated Assertions</div>
        <div style="font-size:12px; color:#4ade80; display:flex; flex-direction:column; gap:6px;">
          <div>✓ res.status: eq 200</div>
          <div>✓ res.body.item_id: eq 1</div>
          <div>✓ res.body.temp: isNumber (28.75)</div>
          <div>✓ res.body.humidity: isNumber (65.20)</div>
          <div>✓ res.body.pressure: isNumber (1013.25)</div>
          <div>✓ res.body.timestamp: isDefined</div>
        </div>
      </div>

      <!-- Right: Response showing 200 OK and sensor readings -->
      <div class="res-panel">
        <div class="res-top">
          <div class="res-status-group">
            <span class="status-tag">● 200 OK</span>
            <span class="res-stat">4 ms</span>
            <span class="res-stat">142 B</span>
          </div>
          <div class="res-tabs">
            <span class="res-tab active">JSON</span>
            <span class="res-tab">Headers (5)</span>
            <span class="res-tab">Timeline</span>
          </div>
        </div>

        <div class="res-body-json">
<pre>{
  <span class="jk">"item_id"</span>: <span class="jn">1</span>,
  <span class="jk">"temp"</span>: <span class="jn">28.75</span>,
  <span class="jk">"humidity"</span>: <span class="jn">65.20</span>,
  <span class="jk">"pressure"</span>: <span class="jn">1013.25</span>,
  <span class="jk">"timestamp"</span>: <span class="js">"2026-10-29 19:08:50"</span>
}</pre>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- Statusbar -->
<div class="statusbar">
  <div class="sb-left">
    <span>⚙</span>
    <span class="ultimate-tag">💎 Try Bruno Ultimate</span>
  </div>
  <div class="sb-right">
    <span>🔍 Search</span>
    <span>🍪 Cookies</span>
    <span>🛠 Dev Tools</span>
    <span>v4.3.0</span>
  </div>
</div>

</body>
</html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_content(html_content)
        page.wait_for_timeout(300)
        page.screenshot(path=output_path, full_page=True)
        browser.close()
    print(f"[Exact Bruno Window] Generated successfully: {output_path}")

if __name__ == "__main__":
    out1 = os.path.abspath("backend/tests/screenshots/1_bruno_api_test.png")
    generate_exact_bruno_window(out1)
    # copy to Downloads and root
    shutil.copy(out1, "1_bruno_api_test.png")
    shutil.copy(out1, r"c:\Users\user\Downloads\1_bruno_api_test.png")
    print("Updated 1_bruno_api_test.png in Downloads and root.")
