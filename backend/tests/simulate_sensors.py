#!/usr/bin/env python3
"""
Simulate an ESP32 Cucumber board: publishes temperature, humidity, and pressure
telemetry to MQTT and obeys the /cn466 command protocol (led / ping) like the
real firmware. Useful for testing Node-RED Dashboard, MQTT Collector, and the
Telegram voice AI agent without hardware.

Protocol (mirrors firmware/src/main.cpp):
  - subscribes to /cn466/cmd/<node> and /cn466/cmd/all
  - publishes acknowledgements to /cn466/ack/<node>
  - telemetry on /cn466/data includes an "led" field

Usage:
    python backend/tests/simulate_sensors.py [--broker localhost] [--port 1883] [--node 1] [--interval 3] [--once] [--hot] [--no-ack]

Requires paho-mqtt >= 2.0  (pip install "paho-mqtt>=2.0")
"""

import argparse
import json
import os
import random
import sys
import time

import paho.mqtt.client as mqtt

# Same palette as the firmware (firmware/src/main.cpp kLedColors)
LED_COLORS = {
    "red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255),
    "yellow": (255, 255, 0), "orange": (255, 165, 0), "purple": (128, 0, 128),
    "cyan": (0, 255, 255), "white": (255, 255, 255), "pink": (255, 105, 180),
    "off": (0, 0, 0),
}

HOT_TARGET_C = 33.0      # --hot drifts the simulated temperature up to this
HOT_RAMP_SECONDS = 120.0  # ... over roughly two minutes


def parse_color(value):
    """Return canonical color name ('red', '#rrggbb', 'off') or None."""
    if not isinstance(value, str):
        return None
    c = value.strip().lower()
    if c in LED_COLORS:
        return c
    if len(c) == 7 and c.startswith("#"):
        try:
            int(c[1:], 16)
            return c
        except ValueError:
            return None
    return None


def _rgb_of(canonical):
    if canonical in LED_COLORS:
        return LED_COLORS[canonical]
    if canonical.startswith("#"):
        return tuple(int(canonical[i:i + 2], 16) for i in (1, 3, 5))
    return (0, 0, 0)


_ANSI_OK = None


def ansi_supported():
    global _ANSI_OK
    if _ANSI_OK is not None:
        return _ANSI_OK
    ok = False
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        ok = False
    elif os.name == "nt":
        try:
            import colorama  # type: ignore
            colorama.just_fix_windows_console()
            ok = True
        except Exception:
            try:
                import ctypes
                k32 = ctypes.windll.kernel32
                handle = k32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
                mode = ctypes.c_uint()
                if k32.GetConsoleMode(handle, ctypes.byref(mode)):
                    # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                    ok = bool(mode.value & 0x0004) or bool(
                        k32.SetConsoleMode(handle, mode.value | 0x0004)
                    )
            except Exception:
                ok = False
    else:
        ok = True
    _ANSI_OK = ok
    return ok


class VirtualBoard:
    """Faithful software twin of the Cucumber board's command protocol."""

    def __init__(self, node_id, no_ack=False):
        self.node = node_id
        self.no_ack = no_ack
        self.led_color = "off"          # canonical name / '#rrggbb' / 'off'
        self.led_mode = "solid"         # 'solid' | 'blink'
        self.led_brightness = 60
        self.latest = {"temp": None, "humidity": None, "pressure": None}
        self.started = time.time()
        self.client = None
        self.ack_topic = f"/cn466/ack/{node_id}"

    # ---- LED -------------------------------------------------------------
    def set_led(self, canonical, mode, brightness):
        self.led_color = canonical
        self.led_mode = "solid" if canonical == "off" else mode
        self.led_brightness = brightness
        self.print_led()

    def print_led(self):
        mode_txt = f" ({self.led_mode})" if self.led_mode == "blink" else ""
        if ansi_supported() and self.led_color != "off":
            r, g, b = _rgb_of(self.led_color)
            # '##' works on consoles that can't encode the U+2588 block char
            utf8 = "utf" in (getattr(sys.stdout, "encoding", "") or "").lower()
            blocks = "██" if utf8 else "##"
            block = f"\x1b[38;2;{r};{g};{b}m{blocks}\x1b[0m"
            try:
                print(f"[LED] {block} {self.led_color}{mode_txt} (brightness {self.led_brightness})")
            except UnicodeEncodeError:
                print(f"[LED] {self.led_color}{mode_txt} (brightness {self.led_brightness})")
        else:
            print(f"[LED] {self.led_color}{mode_txt} (brightness {self.led_brightness})")

    # ---- Acks ------------------------------------------------------------
    def ack(self, payload):
        if self.no_ack:
            print(f"[ACK suppressed by --no-ack] {json.dumps(payload)}")
            return
        self.client.publish(self.ack_topic, json.dumps(payload))

    def ack_error(self, cmd_id, error):
        self.ack({"id": cmd_id, "node": self.node, "ok": False, "error": error})

    # ---- Command handling -------------------------------------------------
    def on_message(self, client, userdata, msg):
        try:
            cmd = json.loads(msg.payload.decode("utf-8", "replace"))
            if not isinstance(cmd, dict):
                raise ValueError("not a JSON object")
        except Exception:
            self.ack_error(None, "bad json")
            return

        cmd_id = cmd.get("id")
        action = cmd.get("action")
        if not isinstance(action, str) or not action:
            self.ack_error(cmd_id, "unknown action")
            return

        if action == "led":
            if "color" not in cmd:
                self.ack_error(cmd_id, "missing color")
                return
            mode = cmd.get("mode", "solid")
            if mode not in ("solid", "blink"):
                self.ack_error(cmd_id, "unknown mode")
                return
            try:
                brightness = int(cmd.get("brightness", 60))
            except (TypeError, ValueError):
                brightness = 60
            brightness = max(0, min(255, brightness))
            canonical = parse_color(cmd.get("color"))
            if canonical is None:
                self.ack_error(cmd_id, "unknown color")
                return
            self.set_led(canonical, mode, brightness)
            self.ack({
                "id": cmd_id, "node": self.node, "ok": True,
                "action": "led", "color": self.led_color, "mode": self.led_mode,
            })
        elif action == "ping":
            self.ack({
                "id": cmd_id, "node": self.node, "ok": True, "action": "ping",
                "rssi": random.randint(-60, -35),
                "uptime_s": int(time.time() - self.started),
                "led": {"color": self.led_color, "mode": self.led_mode},
                "temp": self.latest["temp"],
                "humidity": self.latest["humidity"],
                "pressure": self.latest["pressure"],
            })
        else:
            self.ack_error(cmd_id, "unknown action")


def main():
    parser = argparse.ArgumentParser(
        description="Simulate Cucumber sensor MQTT telemetry + command protocol (virtual board)"
    )
    parser.add_argument("--broker", default="localhost", help="MQTT Broker host (default: localhost)")
    parser.add_argument("--port", type=int, default=1883, help="MQTT Broker port (default: 1883)")
    parser.add_argument("--topic", default="/cn466/data", help="MQTT Topic (default: /cn466/data)")
    parser.add_argument("--node", type=int, default=1, help="Node ID (default: 1)")
    parser.add_argument("--interval", type=float, default=3.0, help="Publish interval in seconds (default: 3)")
    parser.add_argument("--once", action="store_true", help="Send once and exit")
    parser.add_argument("--hot", action="store_true",
                        help="Drift temperature upward to ~33 C over ~2 minutes (for threshold-rule demos)")
    parser.add_argument("--no-ack", action="store_true",
                        help="Handle commands but never publish acks (simulate an unresponsive board)")
    args = parser.parse_args()

    board = VirtualBoard(args.node, no_ack=args.no_ack)

    # paho-mqtt 2.x: explicit CallbackAPIVersion is required
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"Simulator-Node{args.node}")
    board.client = client

    cmd_topics = [f"/cn466/cmd/{args.node}", "/cn466/cmd/all"]

    def on_connect(client, userdata, flags, reason_code, properties):
        for t in cmd_topics:
            client.subscribe(t)
        print(f"[MQTT] Connected (rc={reason_code}). Subscribed to: {', '.join(cmd_topics)}")
        print(f"[MQTT] Acks will be published to: {board.ack_topic}")

    client.on_connect = on_connect
    client.on_message = board.on_message

    print(f"Connecting to MQTT Broker at {args.broker}:{args.port}...")
    try:
        client.connect(args.broker, args.port, keepalive=60)
    except Exception as exc:
        print(f"Failed to connect to MQTT broker ({args.broker}:{args.port}): {exc}")
        print("Tip: Make sure Mosquitto is running (`docker compose up -d mosquitto`)")
        sys.exit(1)

    client.loop_start()
    print(f"Publishing telemetry to '{args.topic}' as Node {args.node}...")
    if args.hot:
        print(f"[SIM] --hot active: temperature will drift up to ~{HOT_TARGET_C} C "
              f"over ~{int(HOT_RAMP_SECONDS)}s")
    if args.no_ack:
        print("[SIM] --no-ack active: commands are handled but no acks are sent")

    base_temp = 28.5
    base_hum = 65.0
    base_press = 1013.2
    hot_start = time.time() if args.hot else None

    try:
        while True:
            # Generate realistic fluctuating values
            bt = base_temp
            if hot_start is not None:
                ramp = min((time.time() - hot_start) / HOT_RAMP_SECONDS, 1.0)
                bt = base_temp + (HOT_TARGET_C - base_temp) * ramp
            temp = round(bt + random.uniform(-1.5, 2.5), 2)
            hum = round(base_hum + random.uniform(-4.0, 4.0), 2)
            press = round(base_press + random.uniform(-1.0, 1.0), 2)
            board.latest.update(temp=temp, humidity=hum, pressure=press)

            payload = {
                "node": args.node,
                "temp": temp,
                "humidity": hum,
                "pressure": press,
                "led": board.led_color,
            }

            payload_str = json.dumps(payload)
            res = client.publish(args.topic, payload_str)
            if res.rc == mqtt.MQTT_ERR_SUCCESS:
                print(f"[SENT] {payload_str}")
            else:
                print(f"[ERROR] Publish returned code: {res.rc}")

            if args.once:
                time.sleep(0.5)
                break

            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopping simulation...")
    finally:
        client.loop_stop()
        client.disconnect()
        print("Disconnected.")


if __name__ == "__main__":
    main()
