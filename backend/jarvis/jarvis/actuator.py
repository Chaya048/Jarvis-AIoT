"""Send commands to the Cucumber board over MQTT and wait for its acknowledgement.

Protocol (shared with firmware/src/main.cpp and backend/tests/simulate_sensors.py):
  command -> /cn466/cmd/<node>   {"id": "a1b2c3d4", "action": "led", "color": "red", "mode": "solid"}
  ack     <- /cn466/ack/<node>   {"id": "a1b2c3d4", "node": 1, "ok": true, ...}
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

log = logging.getLogger(__name__)

LED_COLORS = ["red", "green", "blue", "yellow", "orange", "purple", "cyan", "white", "pink", "off"]
LED_MODES = ["solid", "blink"]


class BoardLink:
    def __init__(self, host: str, port: int = 1883, cmd_prefix: str = "/cn466/cmd",
                 ack_prefix: str = "/cn466/ack", ack_timeout_s: float = 3.0):
        self.host = host
        self.port = port
        self.cmd_prefix = cmd_prefix.rstrip("/")
        self.ack_prefix = ack_prefix.rstrip("/")
        self.ack_timeout_s = ack_timeout_s
        self._client: mqtt.Client | None = None
        self._connected = threading.Event()
        self._pending: dict[str, tuple[asyncio.AbstractEventLoop, asyncio.Future]] = {}
        self._lock = threading.Lock()

    # -- connection -------------------------------------------------------
    def start(self) -> None:
        if self._client is not None:
            return
        client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"jarvis-{uuid.uuid4().hex[:6]}")
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=15)
        client.connect_async(self.host, self.port, keepalive=30)
        client.loop_start()
        self._client = client

    def stop(self) -> None:
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None
            self._connected.clear()

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("MQTT connect failed: %s", reason_code)
            return
        client.subscribe(f"{self.ack_prefix}/#")
        self._connected.set()
        log.info("MQTT connected to %s:%s, listening on %s/#", self.host, self.port, self.ack_prefix)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self._connected.clear()
        if reason_code.is_failure:
            log.warning("MQTT disconnected: %s (will reconnect)", reason_code)
        else:
            log.info("MQTT disconnected")

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8", errors="replace"))
        except ValueError:
            return
        if not isinstance(payload, dict):
            return
        req_id = str(payload.get("id") or "")
        with self._lock:
            waiter = self._pending.pop(req_id, None)
        if waiter:
            loop, fut = waiter
            loop.call_soon_threadsafe(lambda: fut.done() or fut.set_result(payload))

    # -- commands ---------------------------------------------------------
    async def send(self, node: int | str, action: str, **fields: Any) -> dict:
        """Publish a command and wait for the board's ack.

        Returns {"delivered": bool, "ack": {...} | None, "command": {...}, "error": str | None}.
        `delivered` is True only when the board itself confirmed (ok=true).
        """
        self.start()
        # Give a fresh connection a moment instead of failing on the first call.
        if not self._connected.is_set():
            await asyncio.to_thread(self._connected.wait, 3.0)
        req_id = uuid.uuid4().hex[:8]
        command = {"id": req_id, "action": action, **fields}
        topic = f"{self.cmd_prefix}/{node}"
        if not self._connected.is_set():
            return {"delivered": False, "ack": None, "command": command,
                    "error": f"เชื่อมต่อ MQTT broker ({self.host}:{self.port}) ไม่ได้"}

        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        with self._lock:
            self._pending[req_id] = (loop, fut)
        info = self._client.publish(topic, json.dumps(command), qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            with self._lock:
                self._pending.pop(req_id, None)
            return {"delivered": False, "ack": None, "command": command, "error": f"publish ล้มเหลว rc={info.rc}"}
        try:
            ack = await asyncio.wait_for(fut, timeout=self.ack_timeout_s)
        except asyncio.TimeoutError:
            with self._lock:
                self._pending.pop(req_id, None)
            return {"delivered": False, "ack": None, "command": command,
                    "error": f"ส่งคำสั่งแล้ว แต่บอร์ด node {node} ไม่ตอบกลับภายใน {self.ack_timeout_s:g} วินาที"}
        ok = bool(ack.get("ok"))
        return {"delivered": ok, "ack": ack, "command": command, "error": None if ok else ack.get("error")}

    async def set_led(self, node: int, color: str, mode: str = "solid") -> dict:
        return await self.send(node, "led", color=color, mode=mode)

    async def ping(self, node: int) -> dict:
        return await self.send(node, "ping")
