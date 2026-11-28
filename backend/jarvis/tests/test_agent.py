import pytest

from jarvis.agent import Agent
from jarvis.fallback import plan
from jarvis.llm import LLMClient, LLMError, LLMReply, ToolCall, _calls_from_text
from jarvis.speech import speakable


class ScriptedLLM:
    """Pretends to be the model: returns pre-written replies and records what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    async def chat(self, messages, tools=None):
        self.seen.append(list(messages))  # snapshot: the agent keeps appending to the same list
        return self.replies.pop(0)


class DownLLM:
    async def chat(self, messages, tools=None):
        raise LLMError("connection refused")


@pytest.mark.asyncio
async def test_agent_tool_loop(ctx, settings):
    llm = ScriptedLLM([
        LLMReply("", [ToolCall("c1", "get_current_readings", {"node": 1})]),
        LLMReply("ตอนนี้ 28 องศา สบายครับ"),
    ])
    agent = Agent(llm, settings)
    res = await agent.run(ctx, "ห้องร้อนไหม")
    assert res.text == "ตอนนี้ 28 องศา สบายครับ"
    assert res.trace[0]["name"] == "get_current_readings"
    # the tool result was fed back to the model
    tool_msg = llm.seen[1][-1]
    assert tool_msg["role"] == "tool" and '"temp_c": 28.0' in tool_msg["content"]
    # memory keeps the turn
    assert len(agent.memory[ctx.chat_id]) == 2


@pytest.mark.asyncio
async def test_agent_falls_back_when_llm_down(ctx, settings):
    res = await Agent(DownLLM(), settings).run(ctx, "เปิดไฟสีแดง")
    assert res.used_fallback
    assert ctx.board.sent[-1][1]["color"] == "red"
    assert "แดง" in res.text or "red" in res.text


@pytest.mark.asyncio
async def test_grounding_guard_nudges_model_that_guessed(ctx, settings):
    llm = ScriptedLLM([
        LLMReply("ห้องร้อนนิดหน่อย"),                                   # made-up answer, no tool
        LLMReply("", [ToolCall("c1", "get_current_readings", {})]),     # after the nudge
        LLMReply("ตอนนี้ 28 องศาครับ"),
    ])
    res = await Agent(llm, settings).run(ctx, "ห้องร้อนไหม")
    assert res.text == "ตอนนี้ 28 องศาครับ" and res.trace[0]["name"] == "get_current_readings"
    assert "Do not guess" in llm.seen[1][-1]["content"]


@pytest.mark.asyncio
async def test_guard_runs_read_only_tool_if_model_keeps_guessing(ctx, settings):
    llm = ScriptedLLM([LLMReply("ร้อนนิดหน่อย"), LLMReply("ร้อนขึ้นครับ"), LLMReply("ร้อนขึ้น 2.9 องศาครับ")])
    res = await Agent(llm, settings).run(ctx, "ชั่วโมงที่ผ่านมาร้อนขึ้นไหม")
    assert res.trace[0]["name"] == "get_history_summary" and res.trace[0]["forced"]
    assert res.text == "ร้อนขึ้น 2.9 องศาครับ"


@pytest.mark.asyncio
async def test_guard_never_forces_side_effects(ctx, settings):
    llm = ScriptedLLM([LLMReply("โอเค"), LLMReply("เปิดแล้วครับ")])
    res = await Agent(llm, settings).run(ctx, "เปิดไฟสีแดง")
    assert ctx.board.sent == [] and res.trace == []


@pytest.mark.asyncio
async def test_no_nudge_for_small_talk_and_chinese_retry(ctx, settings):
    llm = ScriptedLLM([LLMReply("ผมช่วยเรื่องห้องเท่านั้นครับ了"), LLMReply("ผมช่วยเรื่องห้องเท่านั้นครับ")])
    res = await Agent(llm, settings).run(ctx, "แต่งกลอนเรื่องแมวให้หน่อย")
    assert res.text == "ผมช่วยเรื่องห้องเท่านั้นครับ" and res.llm_calls == 2


def test_ungrounded_numbers():
    from jarvis.agent import ungrounded_numbers
    trace = [{"name": "get_current_readings", "result": {"temp_c": 31.24, "humidity_pct": 68.0}}]
    assert ungrounded_numbers("31.2 องศา ความชื้น 68%", trace, "ห้องร้อนไหม") == []
    assert ungrounded_numbers("ประมาณ 31 องศา", trace, "") == []
    assert ungrounded_numbers("ห้องร้อน 68.2 องศา", trace, "") == ["68.2"]
    assert ungrounded_numbers("ตั้งกฎที่ 30 องศา", trace, "ถ้าเกิน 30 องศา") == []
    assert ungrounded_numbers("อะไรก็ได้ 99", [], "") == []


@pytest.mark.asyncio
async def test_wrong_number_replaced_by_template(ctx, settings):
    llm = ScriptedLLM([LLMReply("", [ToolCall("c1", "get_current_readings", {})]), LLMReply("ห้องร้อน 60.2 องศา")])
    res = await Agent(llm, settings).run(ctx, "ห้องร้อนไหม")
    assert "28.0 °C" in res.text and res.trace[-1]["name"] == "number_check"


@pytest.mark.asyncio
async def test_numbers_added_when_answer_has_none(ctx, settings):
    llm = ScriptedLLM([LLMReply("", [ToolCall("c1", "get_current_readings", {})]), LLMReply("ห้องร้อนมากครับ")])
    res = await Agent(llm, settings).run(ctx, "ห้องร้อนไหม")
    assert res.text.startswith("ห้องร้อนมากครับ") and "28.0 °C" in res.text


@pytest.mark.asyncio
async def test_failed_action_never_reported_as_success(ctx, settings):
    ctx.board.online = False
    llm = ScriptedLLM([LLMReply("", [ToolCall("c1", "set_led", {"color": "off"})]), LLMReply("ไฟถูกปิดแล้ว")])
    res = await Agent(llm, settings).run(ctx, "ปิดไฟ")
    assert "ไม่ตอบ" in res.text and "ไฟถูกปิดแล้ว" not in res.text
    assert res.trace[-1]["name"] == "action_check"


@pytest.mark.asyncio
async def test_heat_index_only_answer_gets_real_temperature(ctx, settings):
    llm = ScriptedLLM([LLMReply("", [ToolCall("c1", "get_current_readings", {})]), LLMReply("รู้สึกเหมือน 29.4 องศา")])
    res = await Agent(llm, settings).run(ctx, "ห้องร้อนไหม")
    assert res.text.startswith("node 1: อุณหภูมิ 28.0 °C แต่รู้สึกเหมือน") and "เพราะความชื้นสูง" in res.text


@pytest.mark.asyncio
async def test_metric_alias_from_field_name(ctx):
    from jarvis.tools import run_tool
    r = await run_tool(ctx, "create_rule", {"metric": "temp_c", "operator": "<", "threshold": 20})
    assert r["ok"] and r["rule"]["metric"] == "temp"


@pytest.mark.asyncio
async def test_mostly_chinese_answer_is_replaced(ctx, settings):
    llm = ScriptedLLM([LLMReply("猫咪睡觉很可爱的诗"), LLMReply("猫咪睡觉")])
    res = await Agent(llm, settings).run(ctx, "แต่งกลอนเรื่องแมวให้หน่อย")
    assert "ช่วยได้เฉพาะ" in res.text


@pytest.mark.asyncio
async def test_agent_stops_after_max_steps(ctx, settings):
    settings.max_agent_steps = 2
    llm = ScriptedLLM([LLMReply("", [ToolCall("c", "list_nodes", {})]), LLMReply("สรุปแล้วครับ")])
    res = await Agent(llm, settings).run(ctx, "x")
    assert res.text == "สรุปแล้วครับ" and res.llm_calls == 2


@pytest.mark.parametrize("text,tool,args", [
    ("ห้องร้อนไหม", "get_current_readings", {}),
    ("เปิดไฟสีน้ำเงิน", "set_led", {"color": "blue", "mode": "solid"}),
    ("ไฟแดงกะพริบ", "set_led", {"color": "red", "mode": "blink"}),
    ("ปิดไฟ node 2", "set_led", {"node": 2, "color": "off"}),
    ("ถ้าอุณหภูมิเกิน 30 องศาให้เปิดไฟแดง", "create_rule",
     {"metric": "temp", "operator": ">", "threshold": 30.0, "action": "led", "led_color": "red"}),
    ("เตือนถ้าความชื้นต่ำกว่า 40", "create_rule", {"metric": "humidity", "operator": "<", "threshold": 40.0}),
    ("ขอกราฟความชื้น", "plot_history", {"metric": "humidity", "minutes": 60}),
    ("มีกฎอะไรบ้าง", "list_rules", {}),
])
def test_fallback_plan(text, tool, args):
    assert plan(text) == [(tool, args)]


def test_tool_call_parsed_from_plain_text():
    calls = _calls_from_text('{"name": "set_led", "arguments": {"color": "red"}}', {"set_led"})
    assert calls[0].name == "set_led" and calls[0].arguments == {"color": "red"}
    assert _calls_from_text("สวัสดีครับ", {"set_led"}) == []


def test_message_conversion_roundtrip():
    msgs = [{"role": "assistant", "content": "", "tool_calls": [{"id": "1", "name": "f", "arguments": {"a": 1}}]},
            {"role": "tool", "tool_call_id": "1", "name": "f", "content": "{}"}]
    o = LLMClient._to_ollama(msgs)
    assert o[0]["tool_calls"][0]["function"]["arguments"] == {"a": 1} and o[1]["tool_name"] == "f"
    oa = LLMClient._to_openai(msgs)
    assert oa[0]["tool_calls"][0]["function"]["arguments"] == '{"a": 1}' and oa[1]["tool_call_id"] == "1"


def test_speakable():
    assert speakable("🌡 **28.5°C** 60%") == "28 จุด 5 องศาเซลเซียส 60 เปอร์เซ็นต์"
