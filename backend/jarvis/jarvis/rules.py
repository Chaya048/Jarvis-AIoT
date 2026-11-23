"""Automation rules: "if <metric> <op> <threshold> on node N then <action>".

Rules are stored in SQLite and checked periodically. A rule fires once when its
condition becomes true (edge trigger) and re-arms only after the value moves back
past the threshold by a small hysteresis, so a reading hovering at 30.0/30.1 °C
does not spam the chat.
"""

from __future__ import annotations

import operator
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable

METRICS = {
    "temp": ("temp_c", "อุณหภูมิ", "°C", 0.3),
    "humidity": ("humidity_pct", "ความชื้น", "%", 1.0),
    "pressure": ("pressure_hpa", "ความดัน", "hPa", 0.3),
    "heat_index": ("heat_index_c", "ดัชนีความร้อน", "°C", 0.3),
}
OPERATORS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}
ACTIONS = ["notify", "led"]


@dataclass
class Rule:
    id: int
    chat_id: int
    node: int
    metric: str
    op: str
    threshold: float
    action: str
    led_color: str | None
    active: bool
    triggered: bool
    created_at: str

    def describe(self) -> str:
        _, label, unit, _ = METRICS[self.metric]
        from .fallback import COLOR_TH

        act = "แจ้งเตือนในแชท"
        if self.action == "led":
            act = f"เปิดไฟสี{COLOR_TH.get(self.led_color, self.led_color)}กะพริบ และแจ้งเตือน"
        return f"#{self.id}: ถ้า{label} node {self.node} {self.op} {self.threshold:g}{unit} → {act}"

    def to_dict(self) -> dict:
        return {"rule_id": self.id, "node": self.node, "metric": self.metric, "operator": self.op,
                "threshold": self.threshold, "action": self.action, "led_color": self.led_color,
                "triggered_now": self.triggered, "description": self.describe()}


class RuleStore:
    def __init__(self, data_dir: str):
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        self.path = str(Path(data_dir) / "rules.db")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    node INTEGER NOT NULL,
                    metric TEXT NOT NULL,
                    op TEXT NOT NULL,
                    threshold REAL NOT NULL,
                    action TEXT NOT NULL,
                    led_color TEXT,
                    active INTEGER NOT NULL DEFAULT 1,
                    triggered INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )"""
            )

    def _rows(self, sql: str, args: tuple = ()) -> list[Rule]:
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(sql, args).fetchall()
        return [Rule(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], bool(r[8]), bool(r[9]), r[10]) for r in rows]

    def add(self, chat_id: int, node: int, metric: str, op: str, threshold: float,
            action: str, led_color: str | None) -> Rule:
        if metric not in METRICS:
            raise ValueError(f"metric ต้องเป็นหนึ่งใน {list(METRICS)}")
        if op not in OPERATORS:
            raise ValueError(f"operator ต้องเป็นหนึ่งใน {list(OPERATORS)}")
        if action not in ACTIONS:
            raise ValueError(f"action ต้องเป็นหนึ่งใน {ACTIONS}")
        if action == "led" and not led_color:
            raise ValueError("action=led ต้องระบุ led_color")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            cur = conn.execute(
                "INSERT INTO rules (chat_id, node, metric, op, threshold, action, led_color, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (chat_id, int(node), metric, op, float(threshold), action,
                 led_color if action == "led" else None, now),
            )
            rule_id = cur.lastrowid
        return self.get(rule_id)

    def get(self, rule_id: int) -> Rule | None:
        rows = self._rows("SELECT * FROM rules WHERE id = ?", (int(rule_id),))
        return rows[0] if rows else None

    def list(self, chat_id: int | None = None) -> list[Rule]:
        if chat_id is None:
            return self._rows("SELECT * FROM rules WHERE active = 1 ORDER BY id")
        return self._rows("SELECT * FROM rules WHERE active = 1 AND chat_id = ? ORDER BY id", (chat_id,))

    def count(self, chat_id: int) -> int:
        return len(self.list(chat_id))

    def delete(self, chat_id: int, rule_id: int) -> bool:
        with closing(sqlite3.connect(self.path)) as conn, conn:
            cur = conn.execute("DELETE FROM rules WHERE id = ? AND chat_id = ?", (int(rule_id), chat_id))
            return cur.rowcount > 0

    def set_triggered(self, rule_id: int, triggered: bool) -> None:
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE rules SET triggered = ? WHERE id = ?", (int(triggered), rule_id))


def evaluate(rule: Rule, value: float) -> bool | None:
    """New `triggered` state for this value, or None if nothing changes."""
    _, _, _, hysteresis = METRICS[rule.metric]
    cond = OPERATORS[rule.op](value, rule.threshold)
    if not rule.triggered and cond:
        return True
    if rule.triggered and not cond:
        # Re-arm only once the value is clearly back on the safe side.
        if rule.op in (">", ">="):
            back = value < rule.threshold - hysteresis
        else:
            back = value > rule.threshold + hysteresis
        if back:
            return False
    return None


Notify = Callable[[int, str], Awaitable[None]]


class RuleEngine:
    def __init__(self, store: RuleStore, sensors, board, notify: Notify):
        self.store = store
        self.sensors = sensors
        self.board = board
        self.notify = notify

    async def check_once(self) -> list[str]:
        """Evaluate all rules once. Returns log lines (handy for tests and the CLI)."""
        events: list[str] = []
        rules = self.store.list()
        cache: dict[int, dict | None] = {}
        for rule in rules:
            if rule.node not in cache:
                try:
                    cache[rule.node] = await self.sensors.latest(rule.node)
                except Exception as exc:  # REST down: skip this round quietly
                    events.append(f"rule {rule.id}: อ่านข้อมูลไม่ได้ ({exc})")
                    cache[rule.node] = None
            reading = cache[rule.node]
            if not reading or reading.get("stale"):
                continue
            key, label, unit, _ = METRICS[rule.metric]
            value = reading.get(key)
            if value is None:
                continue
            new_state = evaluate(rule, value)
            if new_state is None:
                continue
            self.store.set_triggered(rule.id, new_state)
            if new_state:
                text = f"⚠️ กฎ #{rule.id} ทำงาน: {label} node {rule.node} = {value:g}{unit} ({rule.op} {rule.threshold:g}{unit})"
                if rule.action == "led":
                    from .fallback import COLOR_TH

                    color_th = COLOR_TH.get(rule.led_color, rule.led_color)
                    res = await self.board.set_led(rule.node, rule.led_color, "blink")
                    text += (f"\n💡 เปิดไฟสี{color_th}กะพริบแล้ว (บอร์ดยืนยัน ✅)" if res["delivered"]
                             else f"\n💡 พยายามเปิดไฟสี{color_th} แต่บอร์ดไม่ยืนยัน: {res['error']}")
            else:
                text = f"✅ กฎ #{rule.id}: {label} node {rule.node} กลับสู่ปกติแล้ว ({value:g}{unit})"
                if rule.action == "led":
                    await self.board.set_led(rule.node, "off")
            events.append(text)
            try:
                await self.notify(rule.chat_id, text)
            except Exception as exc:  # one unreachable chat must not stop the other rules
                events.append(f"rule {rule.id}: แจ้งเตือนไม่สำเร็จ ({exc})")
        return events
