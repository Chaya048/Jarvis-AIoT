import os
import sqlite3
from contextlib import closing
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

DB_PATH = os.environ.get("DATABASE_PATH", "data.db")
try:
    DEFAULT_NODE = int(os.environ.get("DEFAULT_NODE", "1"))
except (ValueError, TypeError):
    DEFAULT_NODE = 1

app = FastAPI(title="Cucumber ESP32-S2 REST API")

# Enable CORS for Telegram Mini App & external browsers
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def init_db():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        sqlcmd = """
        CREATE TABLE IF NOT EXISTS data (
            _id INTEGER PRIMARY KEY AUTOINCREMENT,
            node INTEGER,
            temp REAL,
            humidity REAL,
            pressure REAL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        """
        conn.execute(sqlcmd)
        conn.commit()

init_db()

@app.get("/")
def read_root():
    return {
        "status": "ok",
        "service": "Cucumber ESP32-S2 Environmental Monitor API",
        "mqtt_port": int(os.environ.get("MQTT_PORT", 1883)),
        "rest_port": 5000,
    }

@app.get("/discovery")
@app.get("/info")
def read_discovery_info():
    return {
        "status": "ok",
        "service": "cn466_server",
        "mqtt_port": int(os.environ.get("MQTT_PORT", 1883)),
        "rest_port": 5000,
        "name": "Cucumber ESP32-S2 Backend"
    }

@app.get("/items")
def read_items_default():
    return read_item(DEFAULT_NODE)

@app.get("/items/{item_id}")
def read_item(item_id: int):
    try:
        with closing(sqlite3.connect(DB_PATH, timeout=5.0)) as conn:
            sqlcmd = """
            SELECT temp, humidity, pressure, timestamp
            FROM data
            WHERE (node = ? OR CAST(node AS INTEGER) = ?)
            ORDER BY _id DESC
            LIMIT 1;
            """
            row = conn.execute(sqlcmd, (item_id, item_id)).fetchone()
    except sqlite3.Error:
        return {"item_id": item_id, "temp": None, "humidity": None, "pressure": None, "timestamp": None}

    if row is None:
        return {"item_id": item_id, "temp": None, "humidity": None, "pressure": None, "timestamp": None}
    return {
        "item_id": item_id,
        "temp": row[0],
        "humidity": row[1],
        "pressure": row[2],
        "timestamp": row[3],
    }

@app.get("/data")
@app.get("/data/{item_id}")
def read_data(item_id: int = DEFAULT_NODE):
    return read_item(item_id)

@app.get("/nodes")
def read_nodes():
    nodes = []
    try:
        with closing(sqlite3.connect(DB_PATH, timeout=5.0)) as conn:
            sqlcmd = """
            SELECT CAST(d.node AS INTEGER) AS node_id, d.temp, d.humidity, d.pressure, d.timestamp
            FROM data d
            INNER JOIN (
                SELECT CAST(node AS INTEGER) AS node_id, MAX(_id) AS max_id
                FROM data
                WHERE node IS NOT NULL AND node != ''
                GROUP BY CAST(node AS INTEGER)
            ) latest ON d._id = latest.max_id
            ORDER BY node_id ASC;
            """
            rows = conn.execute(sqlcmd).fetchall()
            for r in rows:
                nodes.append({
                    "node": r[0],
                    "temp": r[1],
                    "humidity": r[2],
                    "pressure": r[3],
                    "timestamp": r[4],
                })
    except sqlite3.Error as exc:
        return {"nodes": [], "count": 0, "error": str(exc)}
    return {"nodes": nodes, "count": len(nodes)}


def _stats(values):
    vals = [v for v in values if isinstance(v, (int, float))]
    if not vals:
        return None
    return {
        "min": round(min(vals), 2),
        "max": round(max(vals), 2),
        "avg": round(sum(vals) / len(vals), 2),
        "first": round(vals[0], 2),
        "last": round(vals[-1], 2),
        "change": round(vals[-1] - vals[0], 2),
    }


@app.get("/history/{item_id}")
def read_history(item_id: int, minutes: int = 60, limit: int = 300):
    """Readings of one node over the last `minutes` (oldest first).

    Timestamps are UTC (SQLite CURRENT_TIMESTAMP). Long ranges are evenly
    down-sampled to at most `limit` points so charts and LLM prompts stay small.
    """
    minutes = max(1, min(minutes, 7 * 24 * 60))
    limit = max(10, min(limit, 2000))
    try:
        with closing(sqlite3.connect(DB_PATH, timeout=5.0)) as conn:
            rows = conn.execute(
                """
                SELECT timestamp, temp, humidity, pressure
                FROM data
                WHERE CAST(node AS INTEGER) = ?
                  AND timestamp >= datetime('now', ?)
                ORDER BY _id ASC;
                """,
                (item_id, f"-{minutes} minutes"),
            ).fetchall()
    except sqlite3.Error as exc:
        return {"item_id": item_id, "minutes": minutes, "count": 0, "points": [], "stats": {}, "error": str(exc)}

    total = len(rows)
    if total > limit:
        step = total / limit
        rows = [rows[int(i * step)] for i in range(limit - 1)] + [rows[-1]]

    points = [{"timestamp": r[0], "temp": r[1], "humidity": r[2], "pressure": r[3]} for r in rows]
    stats = {
        key: _stats([p[key] for p in points]) for key in ("temp", "humidity", "pressure")
    }
    return {
        "item_id": item_id,
        "minutes": minutes,
        "count": total,
        "returned": len(points),
        "timezone": "UTC",
        "points": points,
        "stats": stats,
    }


@app.get("/miniapp", response_class=HTMLResponse)
@app.get("/webapp", response_class=HTMLResponse)
@app.get("/dashboard", response_class=HTMLResponse)
@app.get("/web", response_class=HTMLResponse)
def get_dashboard():
    html_content = """<!DOCTYPE html>
<html lang="th">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Cucumber IoT - Telegram Mini App</title>
    <!-- Telegram Web Apps SDK -->
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <style>
        :root {
            --bg-color: var(--tg-theme-bg-color, #0f172a);
            --card-bg: var(--tg-theme-secondary-bg-color, #1e293b);
            --text-color: var(--tg-theme-text-color, #f8fafc);
            --hint-color: var(--tg-theme-hint-color, #94a3b8);
            --btn-color: var(--tg-theme-button-color, #0284c7);
            --btn-text: var(--tg-theme-button-text-color, #ffffff);
            --accent-orange: #fb923c;
            --accent-blue: #38bdf8;
            --accent-purple: #c084fc;
            --accent-green: #34d399;
            --border: #334155;
        }
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-color);
            color: var(--text-color);
            margin: 0;
            padding: 16px;
            display: flex;
            flex-direction: column;
            align-items: center;
            min-height: 100vh;
        }
        .container {
            max-width: 520px;
            width: 100%;
        }
        header {
            text-align: center;
            margin-bottom: 16px;
        }
        .tg-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(56, 189, 248, 0.15);
            color: var(--accent-blue);
            border: 1px solid rgba(56, 189, 248, 0.3);
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 600;
            margin-bottom: 8px;
        }
        h1 {
            margin: 4px 0;
            font-size: 22px;
            font-weight: 700;
            color: var(--text-color);
        }
        .greeting {
            font-size: 13.5px;
            color: var(--hint-color);
            margin-top: 2px;
        }
        /* Node Switcher Tabs */
        .node-selector {
            display: flex;
            justify-content: center;
            gap: 8px;
            margin: 14px 0;
        }
        .node-pill {
            background: var(--card-bg);
            color: var(--hint-color);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 6px 14px;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.2s ease;
        }
        .node-pill.active {
            background: var(--btn-color);
            color: var(--btn-text);
            border-color: var(--btn-color);
            box-shadow: 0 2px 8px rgba(2, 132, 199, 0.3);
        }
        /* Status Bar */
        .status-bar {
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 12px 16px;
            margin-bottom: 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 12.5px;
            color: var(--hint-color);
        }
        .status-indicator {
            display: flex;
            align-items: center;
            gap: 6px;
            font-weight: 600;
            color: var(--text-color);
        }
        .pulse {
            width: 8px; height: 8px;
            border-radius: 50%;
            background: var(--accent-green);
            box-shadow: 0 0 8px var(--accent-green);
            animation: pulse-glow 1.8s infinite;
        }
        @keyframes pulse-glow {
            0% { transform: scale(0.9); opacity: 0.6; }
            50% { transform: scale(1.3); opacity: 1; }
            100% { transform: scale(0.9); opacity: 0.6; }
        }
        /* Metric Cards Grid */
        .cards-grid {
            display: flex;
            flex-direction: column;
            gap: 12px;
            margin-bottom: 16px;
        }
        .metric-card {
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 16px;
            position: relative;
            overflow: hidden;
            display: flex;
            align-items: center;
            justify-content: space-between;
            box-shadow: 0 2px 6px rgba(0,0,0,0.15);
        }
        .card-left {
            display: flex;
            flex-direction: column;
        }
        .card-label {
            font-size: 13px;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--hint-color);
            font-weight: 600;
            display: flex;
            align-items: center;
            gap: 6px;
        }
        .card-value {
            font-size: 34px;
            font-weight: 800;
            color: var(--text-color);
            margin: 4px 0 0 0;
            line-height: 1.1;
        }
        .card-unit {
            font-size: 16px;
            font-weight: 500;
            color: var(--hint-color);
            margin-left: 4px;
        }
        .card-right {
            text-align: right;
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 6px;
        }
        .tag-pill {
            padding: 3px 10px;
            border-radius: 20px;
            font-size: 11.5px;
            font-weight: 700;
        }
        .tag-temp { background: rgba(251, 146, 60, 0.2); color: #fb923c; }
        .tag-hum { background: rgba(56, 189, 248, 0.2); color: #38bdf8; }
        .tag-press { background: rgba(192, 132, 252, 0.2); color: #c084fc; }
        .sensor-sub {
            font-size: 11px;
            color: var(--hint-color);
        }
        /* Buttons bar */
        .actions-row {
            display: flex;
            gap: 10px;
            margin-top: 6px;
        }
        .btn {
            flex: 1;
            padding: 12px;
            border-radius: 10px;
            font-size: 14px;
            font-weight: 600;
            border: none;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            transition: opacity 0.15s;
        }
        .btn:active { opacity: 0.8; }
        .btn-primary {
            background: var(--btn-color);
            color: var(--btn-text);
        }
        .btn-secondary {
            background: var(--card-bg);
            color: var(--hint-color);
            border: 1px solid var(--border);
        }
        /* JSON payload details */
        details {
            margin-top: 14px;
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 10px 14px;
            font-size: 12px;
            color: var(--hint-color);
        }
        summary {
            cursor: pointer;
            font-weight: 600;
        }
        pre {
            margin: 8px 0 0 0;
            font-family: Consolas, monospace;
            font-size: 11px;
            color: var(--accent-blue);
            background: rgba(0,0,0,0.3);
            padding: 10px;
            border-radius: 6px;
            overflow-x: auto;
        }
        /* Hidden elements for backward test compatibility */
        #app-title { display: inline; }
        #node-badge { display: inline; }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <div class="tg-badge">
                <span>✈️</span> Telegram Mini App
            </div>
            <h1 id="app-title">Cucumber IoT Monitor</h1>
            <div class="greeting" id="user-greeting">ระบบติดตามสภาพแวดล้อมแบบ Real-time</div>
            <span id="node-badge" style="display:none;">Node <span id="node-val">1</span></span>
        </header>

        <!-- Node Selector -->
        <div class="node-selector" id="node-selector">
            <button class="node-pill active" onclick="switchNode(1)">Node 1</button>
            <button class="node-pill" onclick="switchNode(2)">Node 2</button>
        </div>

        <!-- Live Status Bar -->
        <div class="status-bar">
            <div class="status-indicator">
                <span class="pulse"></span>
                <span id="sys-status">Live Connected</span>
            </div>
            <div>
                อัปเดต: <span id="timestamp-val">กำลังโหลด...</span>
                <span id="active-node-display" style="display:none;">#1</span>
            </div>
        </div>

        <!-- Sensor Metrics Grid -->
        <div class="cards-grid">
            <!-- Temperature Card -->
            <div class="metric-card">
                <div class="card-left">
                    <div class="card-label">🌡️ อุณหภูมิ (Temperature)</div>
                    <div class="card-value"><span id="temp-val">--</span><span class="card-unit">°C</span></div>
                </div>
                <div class="card-right">
                    <span class="tag-pill tag-temp" id="temp-tag">ปกติ</span>
                    <span class="sensor-sub">HTS221 / BMP280</span>
                </div>
            </div>

            <!-- Humidity Card -->
            <div class="metric-card">
                <div class="card-left">
                    <div class="card-label">💧 ความชื้น (Humidity)</div>
                    <div class="card-value"><span id="humidity-val">--</span><span class="card-unit">%</span></div>
                </div>
                <div class="card-right">
                    <span class="tag-pill tag-hum" id="hum-tag">สบาย</span>
                    <span class="sensor-sub">HTS221</span>
                </div>
            </div>

            <!-- Pressure Card -->
            <div class="metric-card">
                <div class="card-left">
                    <div class="card-label">⏱️ ความดันบรรยากาศ (Pressure)</div>
                    <div class="card-value"><span id="pressure-val">--</span><span class="card-unit">hPa</span></div>
                </div>
                <div class="card-right">
                    <span class="tag-pill tag-press" id="press-tag">ปกติ</span>
                    <span class="sensor-sub">BMP280</span>
                </div>
            </div>
        </div>

        <!-- Action Buttons -->
        <div class="actions-row">
            <button class="btn btn-primary" onclick="manualRefresh()">
                <span>🔄</span> รีเฟรชข้อมูล
            </button>
            <button class="btn btn-secondary" onclick="closeMiniApp()">
                <span>✕</span> ปิดหน้าต่าง
            </button>
        </div>

        <!-- Technical Raw JSON Details -->
        <details>
            <summary>ข้อมูลดิบ JSON Telemetry</summary>
            <pre id="raw-json">กำลังรอข้อมูลจากเซิร์ฟเวอร์...</pre>
        </details>
    </div>

    <script>
        let currentNode = 1;
        const tg = window.Telegram?.WebApp;

        // Initialize Telegram Mini App SDK
        if (tg) {
            tg.ready();
            tg.expand();
            // Greet Telegram User
            if (tg.initDataUnsafe && tg.initDataUnsafe.user) {
                const user = tg.initDataUnsafe.user;
                document.getElementById('user-greeting').innerText = `สวัสดีคุณ ${user.first_name || ''} 👋 (Node ${currentNode})`;
            }
        }

        function switchNode(nodeId) {
            currentNode = nodeId;
            document.querySelectorAll('.node-pill').forEach((btn, idx) => {
                btn.classList.toggle('active', (idx + 1) === nodeId);
            });
            if (tg?.HapticFeedback) {
                tg.HapticFeedback.impactOccurred('light');
            }
            fetchSensorData();
        }

        async function fetchSensorData() {
            try {
                const res = await fetch('/items/' + currentNode);
                if (!res.ok) throw new Error('HTTP ' + res.status);
                const data = await res.json();
                
                const t = (data.temp !== null && data.temp !== undefined) ? Number(data.temp).toFixed(2) : '--';
                const h = (data.humidity !== null && data.humidity !== undefined) ? Number(data.humidity).toFixed(2) : '--';
                const p = (data.pressure !== null && data.pressure !== undefined) ? Number(data.pressure).toFixed(2) : '--';

                document.getElementById('temp-val').innerText = t;
                document.getElementById('humidity-val').innerText = h;
                document.getElementById('pressure-val').innerText = p;

                document.getElementById('node-val').innerText = data.item_id || currentNode;
                document.getElementById('active-node-display').innerText = '#' + (data.item_id || currentNode);
                document.getElementById('timestamp-val').innerText = data.timestamp ? data.timestamp.split(' ')[1] || data.timestamp : new Date().toLocaleTimeString('th-TH');
                document.getElementById('raw-json').innerText = JSON.stringify(data, null, 2);
                document.getElementById('sys-status').innerText = 'Live Connected';

                // Dynamic Status Tags
                if (t !== '--') {
                    const tempNum = parseFloat(t);
                    const tTag = document.getElementById('temp-tag');
                    if (tempNum < 24) { tTag.innerText = 'เย็นสบาย'; tTag.style.color = '#38bdf8'; }
                    else if (tempNum <= 32) { tTag.innerText = 'ปกติ'; tTag.style.color = '#34d399'; }
                    else { tTag.innerText = 'ร้อน'; tTag.style.color = '#ef4444'; }
                }
            } catch (err) {
                console.error('Fetch error:', err);
                document.getElementById('sys-status').innerText = 'Reconnecting...';
            }
        }

        function manualRefresh() {
            if (tg?.HapticFeedback) {
                tg.HapticFeedback.impactOccurred('medium');
            }
            fetchSensorData();
        }

        function closeMiniApp() {
            if (tg && typeof tg.close === 'function') {
                tg.close();
            } else {
                window.close();
            }
        }

        fetchSensorData();
        setInterval(fetchSensorData, 2000);
    </script>
</body>
</html>"""
    return HTMLResponse(content=html_content)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=5000)


