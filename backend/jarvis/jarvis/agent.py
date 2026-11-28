"""The agent loop: user text -> LLM -> tool calls -> LLM -> ... -> final Thai answer."""

from __future__ import annotations

import json
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from . import fallback
from .llm import LLMClient, LLMError
from .tools import ToolContext, run_tool, tool_schemas

SYSTEM_PROMPT = """You are "Jarvis" (จาร์วิส), a friendly Thai-speaking assistant that looks after a room.
The room is measured by Cucumber IoT boards (ESP32-S2) with temperature, humidity and pressure sensors
and one RGB LED. You act ONLY through the provided tools.

Rules:
1. Always call a tool to get real data. Never guess or invent sensor values.
2. For conditional requests ("if/ถ้า/เมื่อ ... then ...", "เตือนถ้า...") call create_rule. Use set_led only for "do it now".
3. After set_led, check "delivered". If false, tell the user the board did not confirm and give the error.
4. If a reading has "stale": true, say the board may be offline and the value is the last one received.
5. Reply in Thai (unless the user writes English), 1-3 short sentences, natural for text-to-speech:
   no markdown, no tables, no emoji, round numbers to 1 decimal.
   When you report sensor data, always say the actual numbers (e.g. "31.2 องศา ความชื้น 68%").
6. Use the default node ({default_node}) unless the user names another board/node.
7. For anything unrelated to the room or the boards, answer briefly and politely that you only help with the room.
8. Write Thai or English only. Never use Chinese characters.
9. When reporting readings, say temp_c (the real temperature) first. heat_index_c may follow
   only as "รู้สึกเหมือน X องศา".

Which tool to use (examples):
- "ห้องร้อนไหม", "Is it hot?", "ความชื้นเท่าไหร่" -> get_current_readings
- "ร้อนขึ้นไหม", "ชั่วโมงที่ผ่านมา", "แนวโน้ม" -> get_history_summary
- "ขอกราฟ" -> plot_history
- "เปิดไฟสีแดง", "ปิดไฟ" -> set_led
- "ถ้า...เกิน... ให้...", "เตือนถ้า..." -> create_rule
- "มีกฎอะไรบ้าง" -> list_rules ; "ลบกฎข้อ 2" -> delete_rule
- "บอร์ดออนไลน์ไหม" -> ping_board ; "มีบอร์ดกี่ตัว" -> list_nodes
Current local time: {now}.
"""

NUDGE = ("You answered without calling any tool. Do not guess: call the right tool now "
         "to get real data or to act, then answer.")

DATA_TOOLS = {"get_current_readings", "get_history_summary"}
ACTION_TOOLS = {"set_led", "create_rule", "delete_rule", "ping_board"}


def missing_temperature(answer: str, data_steps: list[dict]) -> bool:
    """A current-readings answer that mentions 'องศา'/°C but not the real air temperature."""
    temps = [s["result"].get("temp_c") for s in data_steps
             if s["name"] == "get_current_readings" and isinstance(s["result"].get("temp_c"), (int, float))]
    if not temps or not re.search(r"องศา|°|ร้อน|หนาว|temp|hot", answer):
        return False
    said = [float(x) for x in NUM_RE.findall(answer)]
    return not any(round(t, d) == x for t in temps for x in said for d in (0, 1))


def action_failed(result: dict) -> bool:
    if result.get("status") == "waiting_for_user_confirmation":
        return False
    return bool(result.get("error")) or result.get("delivered") is False or result.get("ok") is False \
        or result.get("online") is False
READ_ONLY_TOOLS = {"get_current_readings", "list_nodes", "get_history_summary", "list_rules", "ping_board"}
OFF_TOPIC = "ขอโทษครับ ผมช่วยได้เฉพาะเรื่องสภาพห้องและบอร์ด IoT ครับ"

CJK_RE = re.compile(r"[　-〿㐀-䶿一-鿿＀-￯]+")


NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def ungrounded_numbers(answer: str, trace: list[dict], user_text: str) -> list[str]:
    """Numbers in the answer that appear neither in any tool result nor in the question.

    A number counts as grounded if some source value rounds to it (31 or 31.2 for 31.24).
    Only checked when tools ran: small talk has nothing to compare against.
    """
    if not trace:
        return []
    sources: list[float] = []
    for blob in [user_text, *(json.dumps(s["result"], ensure_ascii=False, default=str) for s in trace)]:
        sources += [float(x) for x in NUM_RE.findall(blob)]
    bad = []
    for raw in NUM_RE.findall(answer):
        x = float(raw)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        if not any(round(s, decimals) == x or abs(s - x) < 1e-6 for s in sources):
            bad.append(raw)
    return bad


@dataclass
class AgentResult:
    text: str
    trace: list[dict] = field(default_factory=list)
    photos: list[tuple[bytes, str]] = field(default_factory=list)
    used_fallback: bool = False
    fallback_reason: str = ""
    elapsed_s: float = 0.0
    llm_calls: int = 0
    pending: list[tuple[str, dict, str]] = field(default_factory=list)  # actions awaiting confirmation


class Agent:
    def __init__(self, llm: LLMClient, settings):
        self.llm = llm
        self.settings = settings
        self.memory: dict[int, deque] = defaultdict(lambda: deque(maxlen=settings.history_turns * 2))

    def reset(self, chat_id: int) -> None:
        self.memory.pop(chat_id, None)

    def _system(self) -> str:
        now = datetime.now(ZoneInfo(self.settings.timezone)).strftime("%Y-%m-%d %H:%M")
        return SYSTEM_PROMPT.format(default_node=self.settings.default_node, now=now)

    async def run(self, ctx: ToolContext, user_text: str) -> AgentResult:
        start = time.perf_counter()
        history = self.memory[ctx.chat_id]
        messages = [{"role": "system", "content": self._system()}, *history,
                    {"role": "user", "content": user_text}]
        trace: list[dict] = []
        llm_calls = 0
        tools = tool_schemas()
        text = ""
        nudged = False
        try:
            for step in range(self.settings.max_agent_steps):
                # On the last step, take tools away so the model must answer in words.
                last = step == self.settings.max_agent_steps - 1
                reply = await self.llm.chat(messages, None if last else tools)
                llm_calls += 1
                if not reply.tool_calls:
                    # Grounding guard: small models sometimes "answer" a sensor question from
                    # imagination. If no tool ran yet but the keyword planner thinks one is
                    # needed: 1st time push the model back; 2nd time run the planned tool
                    # ourselves, but only if it is read-only (never act on the board uninvited).
                    planned = fallback.plan(user_text) if not trace and not last else []
                    if planned and not nudged:
                        nudged = True
                        messages.append({"role": "assistant", "content": reply.content})
                        messages.append({"role": "user", "content": NUDGE})
                        continue
                    if planned and all(name in READ_ONLY_TOOLS for name, _ in planned):
                        messages.pop()  # drop the nudge, show the data as if the model had asked
                        messages.pop()
                        calls = [{"id": f"auto{i}", "name": n, "arguments": a} for i, (n, a) in enumerate(planned)]
                        messages.append({"role": "assistant", "content": "", "tool_calls": calls})
                        for c in calls:
                            result = await run_tool(ctx, c["name"], c["arguments"])
                            trace.append({"name": c["name"], "arguments": c["arguments"], "result": result,
                                          "forced": True})
                            messages.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"],
                                             "content": json.dumps(result, ensure_ascii=False, default=str)})
                        continue
                    text = reply.content
                    break
                messages.append({"role": "assistant", "content": reply.content,
                                 "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments}
                                                for c in reply.tool_calls]})
                for call in reply.tool_calls:
                    result = await run_tool(ctx, call.name, call.arguments)
                    trace.append({"name": call.name, "arguments": call.arguments, "result": result})
                    messages.append({"role": "tool", "tool_call_id": call.id, "name": call.name,
                                     "content": json.dumps(result, ensure_ascii=False, default=str)})
        except LLMError as exc:
            if trace:
                # Tools already ran (e.g. the LED is already on). Never repeat side effects:
                # describe what was done instead of re-running the keyword fallback.
                text, fb_trace = "\n".join(fallback.compose(s["name"], s["result"]) for s in trace), []
            else:
                text, fb_trace = await fallback.answer(ctx, user_text)
            return AgentResult(text=text, trace=trace + fb_trace, photos=ctx.photos, used_fallback=True,
                               fallback_reason=str(exc), elapsed_s=time.perf_counter() - start,
                               llm_calls=llm_calls, pending=ctx.pending)

        if CJK_RE.search(text) and llm_calls < self.settings.max_agent_steps + 1:
            # Qwen models sometimes drift into Chinese. Ask once more for Thai only.
            try:
                messages += [{"role": "assistant", "content": text},
                             {"role": "user", "content": "Rewrite your last answer in Thai only, without any Chinese characters."}]
                retry = await self.llm.chat(messages, None)
                llm_calls += 1
                text = retry.content or text
            except LLMError:
                pass
        cleaned = CJK_RE.sub("", text).strip()
        if len(cleaned) < 0.6 * len(text.strip()):
            # Mostly Chinese even after the retry: what is left is gibberish, don't say it.
            cleaned = "" if trace else OFF_TOPIC
        text = cleaned
        bad = ungrounded_numbers(text, trace, user_text)
        if bad:
            # The model quoted a number that no tool returned (e.g. humidity said as temperature).
            # Replace with the deterministic template answer built from the real tool results.
            trace.append({"name": "number_check", "arguments": {"answer": text},
                          "result": {"ungrounded": bad, "action": "replaced with template answer"}})
            text = "\n".join(fallback.compose(s["name"], s["result"]) for s in trace if s["name"] != "number_check")
        failed = [s for s in trace if s["name"] in ACTION_TOOLS and action_failed(s["result"])]
        if failed:
            # Found in testing: the board did not ack, yet the model said "ไฟถูกปิดแล้ว".
            # Never let the model report success for an action that failed.
            trace.append({"name": "action_check", "arguments": {"answer": text},
                          "result": {"failed": [s["name"] for s in failed], "action": "replaced with template answer"}})
            text = "\n".join(fallback.compose(s["name"], s["result"]) for s in trace
                             if s["name"] not in ("number_check", "action_check"))
        elif ctx.pending:
            # Something waits for the user's ✅. A small model may still say "เปิดไฟแล้ว",
            # so describe every step from the real results instead of trusting its wording.
            text = "\n".join(fallback.compose(s["name"], s["result"]) for s in trace if s["name"] != "number_check")
        data_steps = [s for s in trace if s["name"] in DATA_TOOLS and not s["result"].get("error")]
        facts = "\n".join(fallback.compose(s["name"], s["result"]) for s in data_steps)
        if text and data_steps and not NUM_RE.search(text):
            # "ห้องร้อนมาก" with no numbers: keep the model's sentence and add the facts.
            text = text.rstrip(" .") + "\n" + facts
        elif text and data_steps and missing_temperature(text, data_steps):
            # The model quoted only the heat index ("รู้สึกเหมือน 39.6") and dropped the real
            # temperature, which reads as a wrong temperature. Answer from the readings instead.
            text = facts
        if not text and trace:
            text = "\n".join(fallback.compose(s["name"], s["result"]) for s in trace)
        if not text:
            text = "ขอโทษครับ ผมตอบคำถามนี้ไม่ได้ ลองถามใหม่อีกครั้งนะครับ"
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": text})
        return AgentResult(text=text, trace=trace, photos=ctx.photos, elapsed_s=time.perf_counter() - start,
                           llm_calls=llm_calls, pending=ctx.pending)
