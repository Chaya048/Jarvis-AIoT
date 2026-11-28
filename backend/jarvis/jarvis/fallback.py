"""Keyword-based fallback used when the LLM is unreachable.

It understands only a handful of patterns, but it calls the same tools as the LLM,
so the bot keeps working (and students can compare "rules" with "AI").
"""

from __future__ import annotations

import re

from .tools import ToolContext, run_tool

COLOR_WORDS = [
    ("น้ำเงิน", "blue"), ("ฟ้า", "blue"), ("แดง", "red"), ("เขียว", "green"), ("เหลือง", "yellow"),
    ("ส้ม", "orange"), ("ม่วง", "purple"), ("ขาว", "white"), ("ชมพู", "pink"),
    ("red", "red"), ("green", "green"), ("blue", "blue"), ("yellow", "yellow"), ("orange", "orange"),
    ("purple", "purple"), ("cyan", "cyan"), ("white", "white"), ("pink", "pink"),
]
COLOR_TH = {"red": "แดง", "green": "เขียว", "blue": "น้ำเงิน", "yellow": "เหลือง", "orange": "ส้ม",
            "purple": "ม่วง", "cyan": "ฟ้าอมเขียว", "white": "ขาว", "pink": "ชมพู", "off": "ปิด"}
METRIC_WORDS = [
    ("ความชื้น", "humidity"), ("ชื้น", "humidity"), ("humid", "humidity"),
    ("ความดัน", "pressure"), ("pressure", "pressure"),
    ("อุณหภูมิ", "temp"), ("ร้อน", "temp"), ("หนาว", "temp"), ("องศา", "temp"), ("temp", "temp"),
    ("hot", "temp"), ("cold", "temp"), ("warm", "temp"),
]
GT_WORDS = ("เกิน", "มากกว่า", "สูงกว่า", "เกินกว่า", "over", "above", "more than", ">")
LT_WORDS = ("ต่ำกว่า", "น้อยกว่า", "ไม่ถึง", "below", "under", "less than", "<")


def _find(text: str, table) -> str | None:
    for word, value in table:
        if word in text:
            return value
    return None


def _node(text: str) -> int | None:
    m = re.search(r"(?:node|โหนด|บอร์ด|board)\s*(?:ที่\s*)?#?\s*(\d+)", text)
    return int(m.group(1)) if m else None


def _number(text: str) -> float | None:
    m = re.search(r"(-?\d+(?:\.\d+)?)", re.sub(r"(?:node|โหนด|บอร์ด|board)\s*(?:ที่\s*)?#?\s*\d+", "", text))
    return float(m.group(1)) if m else None


def plan(text: str) -> list[tuple[str, dict]]:
    """Map a message to tool calls. Exposed separately so it can be unit-tested."""
    t = text.lower()
    node = _node(t)
    base = {"node": node} if node else {}
    color = _find(t, COLOR_WORDS)
    metric = _find(t, METRIC_WORDS)

    if any(w in t for w in ("ถ้า", "if ", "เมื่อ", "เตือน")) and metric and _number(t) is not None:
        op = "<" if any(w in t for w in LT_WORDS) else ">"
        if "หนาว" in t and not any(w in t for w in GT_WORDS):
            op = "<"
        args = {**base, "metric": metric, "operator": op, "threshold": _number(t)}
        if color:
            args.update(action="led", led_color=color)
        return [("create_rule", args)]
    if any(w in t for w in ("ไฟ", "led", "light", "lamp")):
        # "เปิด" (on) contains "ปิด" (off) as a substring, so look for ปิด not preceded by เ.
        if re.search(r"(?<!เ)ปิด|\boff\b|ดับ", t):
            return [("set_led", {**base, "color": "off"})]
        mode = "blink" if any(w in t for w in ("กะพริบ", "กระพริบ", "blink")) else "solid"
        return [("set_led", {**base, "color": color or "white", "mode": mode})]
    if any(w in t for w in ("กราฟ", "graph", "chart", "plot")):
        return [("plot_history", {**base, "metric": metric or "all", "minutes": 60})]
    if any(w in t for w in ("ลบกฎ", "delete rule")) and _number(t) is not None:
        return [("delete_rule", {"rule_id": int(_number(t))})]
    if any(w in t for w in ("กฎ", "rule")):
        return [("list_rules", {})]
    if any(w in t for w in ("ออนไลน์", "online", "ping")):
        return [("ping_board", base)]
    if any(w in t for w in ("ทุกบอร์ด", "ทุกโหนด", "บอร์ดทั้งหมด", "nodes")):
        return [("list_nodes", {})]
    if any(w in t for w in ("แนวโน้ม", "ที่ผ่านมา", "ย้อนหลัง", "trend", "ชั่วโมง")):
        return [("get_history_summary", {**base, "minutes": 60})]
    if metric or any(w in t for w in ("อากาศ", "ห้อง", "สภาพ", "weather", "room", "ข้อมูล", "data")):
        return [("get_current_readings", base)]
    return []


def _num(v, unit: str) -> str | None:
    return f"{v:.1f} {unit}" if isinstance(v, (int, float)) else None


def _fmt_reading(r: dict) -> str:
    if r.get("error"):
        return f"ขออภัย อ่านข้อมูลไม่ได้: {r['error']}"
    if not r.get("has_data"):
        return f"ยังไม่มีข้อมูลจาก node {r.get('node')} เลยครับ"
    # Real temperature first; the heat index is only "how it feels", so say why it differs.
    temp, hi, hum = r.get("temp_c"), r.get("heat_index_c"), r.get("humidity_pct")
    head = f"node {r['node']}: "
    if _num(temp, "°C"):
        head += f"อุณหภูมิ {_num(temp, '°C')}"
        if _num(hi, "°C") and abs(hi - temp) >= 1:
            why = " เพราะความชื้นสูง" if hi > temp and isinstance(hum, (int, float)) and hum >= 50 else ""
            head += f" แต่รู้สึกเหมือน {_num(hi, '°C')}{why}"
        if r.get("comfort"):
            head += f" · {r['comfort']}"
    else:
        head += "ไม่มีค่าอุณหภูมิ"
    rest = [f"{label} {v}" for label, v in (("ความชื้น", _num(hum, "%")),
                                            ("ความดัน", _num(r.get("pressure_hpa"), "hPa"))) if v]
    s = head + (" · " + " · ".join(rest) if rest else "")
    if r.get("stale"):
        s += f" ⚠️ ข้อมูลนี้เก่า {r['age_seconds']} วินาที บอร์ดอาจออฟไลน์"
    return s


def compose(name: str, result: dict) -> str:
    if result.get("status") == "waiting_for_user_confirmation":
        return f"รอยืนยัน: {result['will_do']}"
    if result.get("error") and name != "get_current_readings":
        return f"ทำไม่สำเร็จครับ: {result['error']}"
    if name == "get_current_readings":
        return _fmt_reading(result)
    if name == "list_nodes":
        if not result["count"]:
            return "ยังไม่พบบอร์ดที่ส่งข้อมูลเข้ามาครับ"
        return "\n".join(_fmt_reading(n) for n in result["nodes"])
    if name == "set_led":
        if result["delivered"]:
            if result["color"] == "off":
                return "ปิดไฟแล้วครับ"
            blink = "แบบกะพริบ" if result["mode"] == "blink" else ""
            return f"เปิดไฟสี{COLOR_TH.get(result['color'], result['color'])}{blink}แล้วครับ บอร์ดยืนยันแล้ว"
        return f"ส่งคำสั่งแล้วแต่บอร์ดไม่ยืนยัน: {result['error']}"
    if name == "ping_board":
        return "บอร์ดออนไลน์ครับ" if result["online"] else f"บอร์ดไม่ตอบ: {result['error']}"
    if name == "create_rule":
        return f"ตั้งกฎแล้วครับ {result['rule']['description']}" if result.get("ok") else f"ตั้งกฎไม่ได้: {result.get('error')}"
    if name == "list_rules":
        if not result["count"]:
            return "ยังไม่มีกฎอัตโนมัติครับ"
        return "\n".join(r["description"] for r in result["rules"])
    if name == "delete_rule":
        return f"ลบกฎ #{result['rule_id']} แล้วครับ" if result["ok"] else f"ลบไม่ได้: {result['error']}"
    if name == "plot_history":
        return "ส่งกราฟให้แล้วครับ" if result.get("ok") else f"วาดกราฟไม่ได้: {result.get('error')}"
    if name == "get_history_summary":
        st = result.get("stats", {}).get("temp")
        if not st:
            return f"ไม่มีข้อมูลใน {result['minutes']} นาทีที่ผ่านมาครับ"
        trend = "สูงขึ้น" if st["change"] > 0.2 else "ลดลง" if st["change"] < -0.2 else "ค่อนข้างคงที่"
        return (f"{result['minutes']} นาทีที่ผ่านมา อุณหภูมิ {st['min']}–{st['max']} °C "
                f"เฉลี่ย {st['avg']} °C แนวโน้ม{trend}")
    return "เรียบร้อยครับ"


HELP = ("(โหมดสำรอง: AI ไม่พร้อมใช้งาน) ลองพูดว่า \"ห้องร้อนไหม\", \"เปิดไฟสีแดง\", \"ปิดไฟ\", "
        "\"ขอกราฟอุณหภูมิ\" หรือ \"ถ้าอุณหภูมิเกิน 30 ให้เปิดไฟแดง\"")


async def answer(ctx: ToolContext, text: str) -> tuple[str, list[dict]]:
    calls = plan(text)
    if not calls:
        return HELP, []
    parts, trace = [], []
    for name, args in calls:
        result = await run_tool(ctx, name, args)
        trace.append({"name": name, "arguments": args, "result": result})
        parts.append(compose(name, result))
    return "\n".join(parts), trace
