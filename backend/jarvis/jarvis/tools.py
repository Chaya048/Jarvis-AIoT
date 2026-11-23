"""The tools the LLM is allowed to call.

Each tool = JSON schema (what the model sees) + an async Python handler (what really runs).
The model never touches MQTT/REST directly: it can only ask for one of these functions,
and every argument is validated here before anything happens on the board.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .actuator import LED_COLORS, LED_MODES, BoardLink
from .charts import plot_history
from .config import Settings
from .rules import ACTIONS, METRICS, OPERATORS, RuleStore
from .sensors import SensorAPI, SensorError


@dataclass
class ToolContext:
    chat_id: int
    settings: Settings
    sensors: SensorAPI
    board: BoardLink
    rules: RuleStore
    photos: list[tuple[bytes, str]] = field(default_factory=list)  # (png, caption) to send back
    # When True, side-effect tools only validate their arguments and queue the action in
    # `pending`; the bot then asks the user to confirm with buttons (used for voice commands).
    confirm_actions: bool = False
    pending: list[tuple[str, dict, str]] = field(default_factory=list)  # (tool, clean args, Thai summary)


SIDE_EFFECT_TOOLS = {"set_led", "create_rule", "delete_rule"}


def _queue(ctx: "ToolContext", name: str, args: dict, summary: str) -> dict:
    ctx.pending.append((name, args, summary))
    return {"status": "waiting_for_user_confirmation", "will_do": summary,
            "note": "ยังไม่ได้ทำ ระบบจะแสดงปุ่มให้ผู้ใช้กดยืนยัน ให้บอกผู้ใช้สั้น ๆ ว่ารอการยืนยัน"}


class ToolError(ValueError):
    """Bad arguments from the model. The message is returned to the model so it can retry."""


Handler = Callable[..., Awaitable[dict]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Handler

    def schema(self) -> dict:
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


# ---------------------------------------------------------------- helpers

def _node(ctx: ToolContext, value: Any) -> int:
    if value in (None, "", "default"):
        return ctx.settings.default_node
    try:
        node = int(float(str(value).strip().lstrip("#")))
    except ValueError as exc:
        raise ToolError(f"node ต้องเป็นตัวเลข ได้ {value!r}") from exc
    if node <= 0:
        raise ToolError("node ต้องมากกว่า 0")
    return node


def _choice(name: str, value: Any, options: list[str], default: str | None = None) -> str:
    if value in (None, "") and default is not None:
        return default
    v = str(value).strip().lower()
    if v not in options:
        raise ToolError(f"{name} ต้องเป็นหนึ่งใน {options} ได้ {value!r}")
    return v


def _minutes(value: Any, default: int = 60) -> int:
    if value in (None, ""):
        return default
    try:
        m = int(float(value))
    except ValueError as exc:
        raise ToolError(f"minutes ต้องเป็นตัวเลข ได้ {value!r}") from exc
    return max(1, min(m, 7 * 24 * 60))


METRIC_ALIASES = {"temp_c": "temp", "temperature": "temp", "อุณหภูมิ": "temp", "humidity_pct": "humidity",
                  "ความชื้น": "humidity", "pressure_hpa": "pressure", "ความดัน": "pressure",
                  "heat_index_c": "heat_index", "heatindex": "heat_index"}

NODE_PARAM = {"type": "integer", "description": "Board/node id. Omit to use the default node."}


# ---------------------------------------------------------------- handlers

async def get_current_readings(ctx: ToolContext, node: Any = None) -> dict:
    n = _node(ctx, node)
    r = await ctx.sensors.latest(n)
    if not r["has_data"]:
        r["note"] = "ยังไม่มีข้อมูลจาก node นี้เลย บอร์ดอาจยังไม่ได้เชื่อมต่อ"
    elif r["stale"]:
        r["note"] = (f"ข้อมูลล่าสุดเก่า {r['age_seconds']} วินาที บอร์ดอาจออฟไลน์ "
                     "ให้บอกผู้ใช้ว่าเป็นค่าล่าสุดที่มี ไม่ใช่ค่าปัจจุบัน")
    return r


async def list_nodes(ctx: ToolContext) -> dict:
    nodes = await ctx.sensors.nodes()
    return {"count": len(nodes), "nodes": nodes}


async def get_history_summary(ctx: ToolContext, node: Any = None, minutes: Any = None) -> dict:
    n = _node(ctx, node)
    m = _minutes(minutes)
    h = await ctx.sensors.history(n, m, limit=60)
    return {"node": n, "minutes": m, "samples": h.get("count", 0), "stats": h.get("stats", {}),
            "note": "change = last - first (positive = rising)"}


async def plot_history_tool(ctx: ToolContext, node: Any = None, metric: Any = None, minutes: Any = None) -> dict:
    n = _node(ctx, node)
    m = _minutes(minutes)
    met = _choice("metric", metric, ["temp", "humidity", "pressure", "all"], "all")
    h = await ctx.sensors.history(n, m, limit=400)
    if not h.get("points"):
        return {"ok": False, "error": f"ไม่มีข้อมูลของ node {n} ใน {m} นาทีที่ผ่านมา"}
    png = await asyncio.to_thread(plot_history, h, met, ctx.settings.timezone)
    ctx.photos.append((png, f"📈 node {n} · {m} นาทีล่าสุด"))
    stats = h.get("stats", {})
    if met != "all":
        # Only give the model the numbers it was asked about: with all three present, a small
        # model once reported temperature stats as "humidity" (found in the held-out eval).
        stats = {met: stats.get(met)}
    return {"ok": True, "chart": "sent to user as an image", "node": n, "minutes": m,
            "samples": h.get("count", 0), "stats": stats}


async def set_led(ctx: ToolContext, color: Any = None, mode: Any = None, node: Any = None) -> dict:
    n = _node(ctx, node)
    c = _choice("color", color, LED_COLORS)
    md = _choice("mode", mode, LED_MODES, "solid")
    if ctx.confirm_actions:
        from .fallback import COLOR_TH
        what = "ปิดไฟ" if c == "off" else f"เปิดไฟสี{COLOR_TH.get(c, c)}{'กะพริบ' if md == 'blink' else ''}"
        return _queue(ctx, "set_led", {"color": c, "mode": md, "node": n}, f"{what} (node {n})")
    res = await ctx.board.set_led(n, c, md)
    return {"node": n, "color": c, "mode": md, "delivered": res["delivered"],
            "board_ack": res["ack"], "error": res["error"]}


async def ping_board(ctx: ToolContext, node: Any = None) -> dict:
    n = _node(ctx, node)
    res = await ctx.board.ping(n)
    return {"node": n, "online": res["delivered"], "board_ack": res["ack"], "error": res["error"]}


async def create_rule(ctx: ToolContext, metric: Any = None, operator: Any = None, threshold: Any = None,
                      action: Any = None, led_color: Any = None, node: Any = None) -> dict:
    n = _node(ctx, node)
    # Small models sometimes copy field names from get_current_readings ("temp_c").
    metric = METRIC_ALIASES.get(str(metric).strip().lower(), metric) if metric is not None else None
    met = _choice("metric", metric, list(METRICS))
    op = _choice("operator", operator, list(OPERATORS))
    try:
        thr = float(threshold)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"threshold ต้องเป็นตัวเลข ได้ {threshold!r}") from exc
    act = _choice("action", action, ACTIONS, "led" if led_color else "notify")
    color = _choice("led_color", led_color, [c for c in LED_COLORS if c != "off"], "red") if act == "led" else None
    if ctx.rules.count(ctx.chat_id) >= ctx.settings.max_rules_per_chat:
        return {"ok": False, "error": f"มีกฎครบ {ctx.settings.max_rules_per_chat} ข้อแล้ว ลบกฎเก่าก่อน"}
    if ctx.confirm_actions:
        from .fallback import COLOR_TH
        _, label, unit, _ = METRICS[met]
        then = f"เปิดไฟสี{COLOR_TH.get(color, color)}" if act == "led" else "แจ้งเตือน"
        return _queue(ctx, "create_rule",
                      {"metric": met, "operator": op, "threshold": thr, "action": act, "led_color": color, "node": n},
                      f"ตั้งกฎ: ถ้า{label} {op} {thr:g}{unit} ให้{then} (node {n})")
    rule = ctx.rules.add(ctx.chat_id, n, met, op, thr, act, color)
    return {"ok": True, "rule": rule.to_dict(),
            "note": f"ระบบจะตรวจทุก {ctx.settings.rule_check_interval_s} วินาที และแจ้งเมื่อเงื่อนไขเป็นจริง"}


async def list_rules(ctx: ToolContext) -> dict:
    rules = ctx.rules.list(ctx.chat_id)
    return {"count": len(rules), "rules": [r.to_dict() for r in rules]}


async def delete_rule(ctx: ToolContext, rule_id: Any = None) -> dict:
    try:
        rid = int(float(rule_id))
    except (TypeError, ValueError) as exc:
        raise ToolError(f"rule_id ต้องเป็นตัวเลข ได้ {rule_id!r}") from exc
    if ctx.confirm_actions:
        if not any(r.id == rid for r in ctx.rules.list(ctx.chat_id)):
            return {"ok": False, "rule_id": rid, "error": "ไม่พบกฎนี้"}
        return _queue(ctx, "delete_rule", {"rule_id": rid}, f"ลบกฎ #{rid}")
    ok = ctx.rules.delete(ctx.chat_id, rid)
    return {"ok": ok, "rule_id": rid, "error": None if ok else "ไม่พบกฎนี้"}


TOOLS: list[Tool] = [
    Tool("get_current_readings",
         "Get the latest temperature (°C), humidity (%), air pressure (hPa), heat index and Thai comfort "
         "label measured by a Cucumber board. Use for any question about the room right now "
         "(hot? cold? humid? 'ห้องร้อนไหม', 'อุณหภูมิเท่าไหร่').",
         {"type": "object", "properties": {"node": NODE_PARAM}}, get_current_readings),
    Tool("list_nodes",
         "List every board (node) that has sent data, with its latest readings.",
         {"type": "object", "properties": {}}, list_nodes),
    Tool("get_history_summary",
         "Min/max/average and change of temperature, humidity and pressure over the last N minutes. "
         "Use for trends ('ร้อนขึ้นไหม', 'ชั่วโมงที่แล้ว').",
         {"type": "object", "properties": {
             "node": NODE_PARAM,
             "minutes": {"type": "integer", "description": "Look-back window in minutes, default 60."}}},
         get_history_summary),
    Tool("plot_history",
         "Draw a line chart of recent sensor history and send it to the user as an image ('ขอกราฟ').",
         {"type": "object", "properties": {
             "node": NODE_PARAM,
             "metric": {"type": "string", "enum": ["temp", "humidity", "pressure", "all"]},
             "minutes": {"type": "integer", "description": "Look-back window in minutes, default 60."}}},
         plot_history_tool),
    Tool("set_led",
         "Turn the RGB LED on the board on/off or change its colour right now. "
         "Use color='off' to turn it off. Result 'delivered' tells whether the board confirmed.",
         {"type": "object", "properties": {
             "color": {"type": "string", "enum": LED_COLORS},
             "mode": {"type": "string", "enum": LED_MODES, "description": "solid (default) or blink"},
             "node": NODE_PARAM},
          "required": ["color"]}, set_led),
    Tool("ping_board",
         "Check whether a board is online right now (it must answer over MQTT).",
         {"type": "object", "properties": {"node": NODE_PARAM}}, ping_board),
    Tool("create_rule",
         "Create an automation rule that is checked continuously in the background, for requests like "
         "'if it gets hotter than 30 turn the light red' or 'เตือนถ้าความชื้นเกิน 80'. "
         "Do NOT use set_led for conditional requests; use this instead.",
         {"type": "object", "properties": {
             "metric": {"type": "string", "enum": list(METRICS)},
             "operator": {"type": "string", "enum": list(OPERATORS)},
             "threshold": {"type": "number"},
             "action": {"type": "string", "enum": ACTIONS,
                        "description": "'notify' = chat message only, 'led' = also light the LED"},
             "led_color": {"type": "string", "enum": [c for c in LED_COLORS if c != "off"]},
             "node": NODE_PARAM},
          "required": ["metric", "operator", "threshold"]}, create_rule),
    Tool("list_rules", "List this user's active automation rules.",
         {"type": "object", "properties": {}}, list_rules),
    Tool("delete_rule", "Delete one automation rule by its id.",
         {"type": "object", "properties": {"rule_id": {"type": "integer"}}, "required": ["rule_id"]},
         delete_rule),
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def tool_schemas() -> list[dict]:
    return [t.schema() for t in TOOLS]


async def run_tool(ctx: ToolContext, name: str, args: dict | None) -> dict:
    """Execute one tool call safely. Never raises: errors become {'error': ...} for the model."""
    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        return {"error": f"ไม่มี tool ชื่อ {name!r} ใช้ได้เฉพาะ {list(TOOLS_BY_NAME)}"}
    args = args if isinstance(args, dict) else {}
    allowed = set(tool.parameters.get("properties", {}))
    clean = {k: v for k, v in args.items() if k in allowed}
    try:
        return await tool.handler(ctx, **clean)
    except ToolError as exc:
        return {"error": str(exc)}
    except SensorError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # keep the bot alive whatever happens
        return {"error": f"{exc.__class__.__name__}: {exc}"}
