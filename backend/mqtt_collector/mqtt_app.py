import os
import sqlite3
import json
import math
import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

DB_PATH = os.environ.get("DATABASE_PATH", "data.db")
MQTT_TOPIC = os.environ.get("MQTT_TOPIC", "/cn466/data")
MQTT_BROKER = os.environ.get("MQTT_BROKER", "mosquitto")
MQTT_PORT = int(os.environ.get("MQTT_PORT", 1883))

def parse_node(val, default=1):
    if val is None:
        return default
    try:
        v = int(val)
        return v if v > 0 else default
    except (ValueError, TypeError):
        pass
    if isinstance(val, str):
        digits = "".join(c for c in val if c.isdigit())
        if digits:
            try:
                v = int(digits)
                return v if v > 0 else default
            except (ValueError, TypeError):
                pass
    return default

def parse_float(val):
    if val is None:
        return None
    try:
        f = float(val)
        return None if math.isnan(f) or math.isinf(f) else f
    except (ValueError, TypeError):
        return None

def init_db(db_path=None):
    path = db_path or DB_PATH
    db_dir = os.path.dirname(path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10.0)
    with conn:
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
    conn.close()

init_db()

def on_connect(client, userdata, flags, reason_code, properties):
    print(f"Connected to MQTT broker with result code: {reason_code}")
    # "<topic>/#" also matches "<topic>" itself. Subscribing to both made the broker
    # deliver every message twice, so each reading was stored twice.
    client.subscribe(f"{MQTT_TOPIC}/#", 0)
    print(f"Subscribed to topic: {MQTT_TOPIC}/# (includes {MQTT_TOPIC})")

def on_message(client, userdata, msg):
    try:
        payload_str = msg.payload.decode("utf-8", errors="replace")
        print(f"Received [{msg.topic}]: {payload_str}")
        payload = json.loads(payload_str)
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object")

        raw_node = payload.get("node")
        if raw_node is None:
            # Fallback to topic suffix if formatted as /cn466/data/<node>
            topic_parts = msg.topic.strip("/").split("/")
            if len(topic_parts) >= 3 and topic_parts[-1].isdigit():
                raw_node = topic_parts[-1]
            else:
                raw_node = 1
        node = parse_node(raw_node, default=1)

        temp = parse_float(payload.get("temp"))
        hum = parse_float(payload.get("humidity"))
        press = parse_float(payload.get("pressure"))

        values = (node, temp, hum, press)
    except (ValueError, KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"Ignoring invalid message: {exc}")
        return

    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    try:
        with conn:
            sqlcmd = 'INSERT INTO data (node, temp, humidity, pressure) VALUES (?, ?, ?, ?);'
            conn.execute(sqlcmd, values)
    except sqlite3.Error as exc:
        print(f"Could not store message: {exc}")
    finally:
        conn.close()

def main():
    init_db()
    mqttc = mqtt.Client(CallbackAPIVersion.VERSION2)
    mqttc.on_connect = on_connect
    mqttc.on_message = on_message

    mqttc.connect_async(MQTT_BROKER, MQTT_PORT, 60)
    print(f"Starting MQTT client connecting to {MQTT_BROKER}:{MQTT_PORT}...")
    mqttc.loop_forever(retry_first_connection=True)

if __name__ == "__main__":
    main()
