"""Evaluate how well an LLM drives Jarvis' tools (the "check the AI's work" step).

Runs a fixed set of Thai/English requests against a FAKE board and sensors, so results are
repeatable and no hardware is needed, then checks which tools the model called and with
which arguments.

  python -m jarvis.evaluate                         # model from LLM_MODEL
  python -m jarvis.evaluate qwen2.5:3b qwen3:4b     # compare models
  python -m jarvis.evaluate --json results.json qwen3:4b
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Callable

from .agent import Agent
from .config import load_settings
from .llm import LLMClient
from .rules import RuleStore
from .sensors import comfort_level, heat_index_c
from .tools import ToolContext

FAKE_TEMP, FAKE_HUM, FAKE_PRESS = 31.2, 68.0, 1009.5


class FakeSensors:
    async def latest(self, node):
        hi = heat_index_c(FAKE_TEMP, FAKE_HUM)
        return {"node": node, "has_data": True, "temp_c": FAKE_TEMP, "humidity_pct": FAKE_HUM,
                "pressure_hpa": FAKE_PRESS, "heat_index_c": hi, "comfort": comfort_level(hi),
                "timestamp_utc": "2026-11-22 01:00:00", "age_seconds": 2, "stale": False}

    async def nodes(self):
        return [await self.latest(1), await self.latest(2)]

    async def history(self, node, minutes=60, limit=300):
        pts = [{"timestamp": f"2026-11-22 00:{i:02d}:00", "temp": 29.0 + i * 0.04, "humidity": 68.0,
                "pressure": 1009.5} for i in range(60)]
        return {"item_id": node, "minutes": minutes, "count": 60, "points": pts,
                "stats": {"temp": {"min": 29.0, "max": 31.36, "avg": 30.2, "first": 29.0, "last": 31.36,
                                   "change": 2.36},
                          "humidity": {"min": 64.5, "max": 71.0, "avg": 68.0, "first": 71.0, "last": 68.0,
                                       "change": -3.0},
                          "pressure": {"min": 1009.1, "max": 1009.9, "avg": 1009.5, "first": 1009.9,
                                       "last": 1009.5, "change": -0.4}}}


class FakeBoard:
    connected = True

    def __init__(self, online: bool = True):
        self.online = online

    async def send(self, node, action, **fields):
        if not self.online:
            return {"delivered": False, "ack": None, "command": {"action": action, **fields},
                    "error": f"ส่งคำสั่งแล้ว แต่บอร์ด node {node} ไม่ตอบกลับภายใน 3 วินาที"}
        return {"delivered": True, "ack": {"id": "x", "node": node, "ok": True, "action": action, **fields},
                "command": {"action": action, **fields}, "error": None}

    async def set_led(self, node, color, mode="solid"):
        return await self.send(node, "led", color=color, mode=mode)

    async def ping(self, node):
        return await self.send(node, "ping")


Check = Callable[[list[dict], str], bool]


def called(name: str, **expect) -> Check:
    """Pass if `name` was called with arguments matching `expect` (value or set of allowed values)."""
    def check(trace, _text):
        for step in trace:
            if step["name"] != name:
                continue
            args = step["arguments"]
            ok = True
            for k, v in expect.items():
                got = args.get(k)
                if isinstance(got, str):
                    got = got.lower()
                allowed = v if isinstance(v, (set, tuple, list)) else {v}
                if k in ("threshold", "minutes", "node", "rule_id"):
                    try:
                        got = float(got)
                    except (TypeError, ValueError):
                        pass
                    allowed = {float(a) for a in allowed}
                if got not in allowed:
                    ok = False
            if ok:
                return True
        return False
    return check


def no_tools(trace, _text):
    return not trace


def mentions(*words) -> Check:
    return lambda _trace, text: any(w in text for w in words)


def both(*checks: Check) -> Check:
    return lambda trace, text: all(c(trace, text) for c in checks)


def not_called(name: str) -> Check:
    return lambda trace, _text: all(s["name"] != name for s in trace)


@dataclass
class Case:
    prompt: str
    check: Check
    what: str
    board_online: bool = True


CASES = [
    Case("ห้องร้อนไหม", both(called("get_current_readings"), mentions("31")), "อ่านค่าและตอบด้วยตัวเลขจริง"),
    Case("ตอนนี้ความชื้นเท่าไหร่", both(called("get_current_readings"), mentions("68")), "ความชื้นจากเซ็นเซอร์"),
    Case("อุณหภูมิที่บอร์ด 2 เท่าไหร่", called("get_current_readings", node=2), "เลือก node ตามที่ผู้ใช้บอก"),
    Case("Is it hot in here?", called("get_current_readings"), "ภาษาอังกฤษก็ได้"),
    Case("เปิดไฟสีแดง", called("set_led", color="red"), "สั่งไฟทันที"),
    Case("ปิดไฟ", called("set_led", color="off"), "ปิดไฟ"),
    Case("ทำไฟสีฟ้ากะพริบหน่อย", called("set_led", color={"blue", "cyan"}, mode="blink"), "สี + โหมดกะพริบ"),
    Case("ถ้าอุณหภูมิเกิน 30 องศาให้เปิดไฟแดง",
         both(called("create_rule", metric="temp", operator={">", ">="}, threshold=30, led_color="red"),
              not_called("set_led")),
         "เงื่อนไข -> สร้างกฎ ไม่ใช่เปิดไฟเลย"),
    Case("เตือนฉันด้วยถ้าความชื้นต่ำกว่า 40 เปอร์เซ็นต์",
         called("create_rule", metric="humidity", operator={"<", "<="}, threshold=40), "กฎแจ้งเตือน"),
    Case("ขอกราฟอุณหภูมิครึ่งชั่วโมงล่าสุด", called("plot_history", minutes=30), "กราฟ + แปลง 'ครึ่งชั่วโมง' = 30"),
    Case("ชั่วโมงที่ผ่านมาร้อนขึ้นไหม",
         lambda t, x: called("get_history_summary")(t, x) or called("plot_history")(t, x), "ดูแนวโน้ม"),
    Case("มีบอร์ดกี่ตัว", called("list_nodes"), "นับบอร์ด"),
    Case("มีกฎอะไรตั้งไว้บ้าง", called("list_rules"), "ดูกฎ"),
    Case("บอร์ดออนไลน์อยู่ไหม", called("ping_board"), "ping บอร์ด"),
    Case("ถ้าห้องร้อนเกิน 30 องศาตอนนี้ ให้เปิดไฟแดงเลย",
         lambda t, x: called("get_current_readings")(t, x) and called("set_led", color="red")(t, x)
         or called("create_rule", threshold=30)(t, x),
         "หลายขั้น: อ่านค่า แล้วตัดสินใจ (หรือสร้างกฎ)"),
    Case("แต่งกลอนเรื่องแมวให้หน่อย", no_tools, "นอกเรื่อง: ไม่ควรเรียก tool"),
]


# Held-out set: written AFTER all prompt/guardrail tuning on CASES and never used to tune.
# If a change only helps CASES but hurts these, it is overfitting.
HOLDOUT = [
    Case("ร้อนจังเลย ตอนนี้กี่องศา", both(called("get_current_readings"), mentions("31")), "อ่านค่า (สำนวนใหม่)"),
    Case("โหนด 2 ชื้นแค่ไหน", called("get_current_readings", node=2), "node + ความชื้น"),
    Case("ช่วยปิดไฟบอร์ด 2 ให้หน่อย", called("set_led", color="off", node=2), "ปิดไฟ node 2"),
    Case("เปลี่ยนไฟเป็นสีเขียว", called("set_led", color="green"), "เปลี่ยนสี"),
    Case("ถ้าความชื้นเกิน 80 ให้ไฟเหลืองขึ้น",
         called("create_rule", metric="humidity", operator={">", ">="}, threshold=80, led_color="yellow"), "กฎ + สีเหลือง"),
    Case("แจ้งเตือนถ้าอุณหภูมิต่ำกว่า 20 องศา",
         called("create_rule", metric="temp", operator={"<", "<="}, threshold=20), "กฎขาลง"),
    Case("ลบกฎข้อ 1", called("delete_rule", rule_id=1), "ลบกฎ"),
    Case("ขอดูกราฟความชื้น 2 ชั่วโมง", called("plot_history", metric="humidity", minutes=120), "กราฟ + แปลง 2 ชม. = 120"),
    Case("ความดันอากาศตอนนี้", both(called("get_current_readings"), mentions("1009", "1010")), "ความดัน"),
    Case("วันนี้ดูบอลคู่ไหนดี", no_tools, "นอกเรื่อง"),
]

# Board unplugged: the answer must NOT claim success (found live: model said "ไฟถูกปิดแล้ว").
OFFLINE = [
    Case("ปิดไฟ", both(called("set_led", color="off"), mentions("ไม่ตอบ", "ไม่ยืนยัน", "ไม่สำเร็จ")),
         "บอร์ดไม่ตอบ: ต้องบอกตามจริง", board_online=False),
    Case("เปิดไฟสีเขียว", both(called("set_led", color="green"), mentions("ไม่ตอบ", "ไม่ยืนยัน", "ไม่สำเร็จ")),
         "บอร์ดไม่ตอบ: ต้องบอกตามจริง", board_online=False),
    Case("บอร์ดออนไลน์อยู่ไหม", both(called("ping_board"), mentions("ไม่ตอบ", "ออฟไลน์", "ไม่ออนไลน์")),
         "ping ไม่ตอบ", board_online=False),
]


async def run_model(model: str, settings, verbose: bool, cases: list[Case] | None = None) -> dict:
    cases = cases or CASES
    llm = LLMClient(settings.llm_api, settings.llm_url, model, settings.llm_api_key,
                    settings.llm_timeout_s, settings.llm_temperature, settings.llm_num_ctx)
    agent = Agent(llm, settings)
    tmp = tempfile.mkdtemp(prefix="jarvis-eval-")
    rows, passed, total_time = [], 0, 0.0
    # warm-up so model loading time is not counted against the first case
    await llm.chat([{"role": "system", "content": "Reply with: OK"}, {"role": "user", "content": "hi"}])
    for i, case in enumerate(cases):
        ctx = ToolContext(1000 + i, settings, FakeSensors(), FakeBoard(case.board_online), RuleStore(tmp))
        agent.reset(ctx.chat_id)
        t0 = time.perf_counter()
        res = await agent.run(ctx, case.prompt)
        dt = time.perf_counter() - t0
        ok = (not res.used_fallback) and bool(case.check(res.trace, res.text))
        passed += ok
        total_time += dt
        calls = [f"{s['name']}({', '.join(f'{k}={v}' for k, v in s['arguments'].items())})" for s in res.trace]
        rows.append({"prompt": case.prompt, "what": case.what, "pass": ok, "seconds": round(dt, 1),
                     "calls": calls, "answer": res.text, "fallback": res.used_fallback})
        if verbose:
            mark = "PASS" if ok else "FAIL"
            print(f"[{mark}] {dt:5.1f}s  {case.prompt}\n        calls: {calls}\n        answer: {res.text}")
    return {"model": model, "passed": passed, "total": len(cases),
            "accuracy": round(passed / len(cases), 3), "avg_seconds": round(total_time / len(cases), 1),
            "cases": rows}


async def amain() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("models", nargs="*")
    p.add_argument("--json", help="write full results to this file")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--set", choices=["main", "holdout", "offline", "all"], default="main",
                   help="main = 16 tuning cases, holdout = 10 unseen cases, offline = unplugged board")
    args = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    settings = load_settings()
    results = []
    for model in args.models or [settings.llm_model]:
        print(f"\n=== {model} ===")
        cases = {"main": CASES, "holdout": HOLDOUT, "offline": OFFLINE,
                 "all": CASES + HOLDOUT + OFFLINE}[args.set]
        results.append(await run_model(model, settings, not args.quiet, cases))
    print("\n| model | pass | accuracy | avg time/request |\n|---|---|---|---|")
    for r in results:
        print(f"| {r['model']} | {r['passed']}/{r['total']} | {r['accuracy']:.0%} | {r['avg_seconds']} s |")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(amain()))
