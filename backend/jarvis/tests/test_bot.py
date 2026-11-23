"""Drive the Telegram handlers with fake Update/Context objects (no network)."""

from types import SimpleNamespace

import pytest
from conftest import FakeBoard, FakeSensors
from test_agent import ScriptedLLM

from jarvis.bot import Jarvis, cmd_led, cmd_rules, format_trace, on_confirm, on_text, on_voice
from jarvis.llm import LLMReply, ToolCall


class FakeMsg:
    def __init__(self, text=None, voice=None):
        self.text, self.voice, self.audio = text, voice, None
        self.sent = []

    async def reply_text(self, text, **kw):
        self.sent.append(("text", text, kw))

    async def reply_photo(self, photo, caption=None):
        self.sent.append(("photo", caption, photo.read()[:4]))

    async def reply_voice(self, voice, filename=None):
        self.sent.append(("voice", filename, voice.read()))


class FakeTTS:
    async def synthesize(self, text):
        return b"ID3fake-mp3"


class FakeSTT:
    def __init__(self, text):
        self.text = text

    async def transcribe(self, audio):
        assert audio == b"OggS..."
        return self.text


async def _noop(*a, **k):
    return None


def make(settings, replies, text=None, voice=None, args=None):
    j = Jarvis(settings)
    j.sensors, j.board, j.tts = FakeSensors(), FakeBoard(), FakeTTS()
    j.agent.llm = ScriptedLLM(replies)
    msg = FakeMsg(text, voice)
    update = SimpleNamespace(effective_message=msg, effective_chat=SimpleNamespace(id=42))
    context = SimpleNamespace(application=SimpleNamespace(bot_data={"jarvis": j}),
                              bot=SimpleNamespace(send_chat_action=_noop), args=args or [])
    return j, msg, update, context


@pytest.mark.asyncio
async def test_text_message_with_trace_and_chart(settings):
    replies = [LLMReply("", [ToolCall("c1", "plot_history", {"metric": "temp", "minutes": 30})]),
               LLMReply("ส่งกราฟให้แล้วครับ")]
    j, msg, update, context = make(settings, replies, text="ขอกราฟอุณหภูมิ")
    await on_text(update, context)
    kinds = [m[0] for m in msg.sent]
    assert kinds == ["text", "photo", "text"]           # trace, chart, answer (voice off by default)
    trace_text, kw = msg.sent[0][1], msg.sent[0][2]
    assert "plot_history" in trace_text and kw["parse_mode"] == "HTML"
    assert msg.sent[1][2] == b"\x89PNG"


@pytest.mark.asyncio
async def test_voice_message_gets_transcript_answer_and_voice(settings):
    async def get_file():
        async def download():
            return bytearray(b"OggS...")
        return SimpleNamespace(download_as_bytearray=download)

    voice = SimpleNamespace(duration=3, get_file=get_file)
    replies = [LLMReply("", [ToolCall("c1", "set_led", {"color": "red"})]), LLMReply("เปิดไฟสีแดงแล้วครับ")]
    j, msg, update, context = make(settings, replies, voice=voice)
    j.stt = FakeSTT("เปิดไฟสีแดง")
    j.pref(42).trace = False
    await on_voice(update, context)
    assert msg.sent[0][1] == "🗣️ ได้ยินว่า: “เปิดไฟสีแดง”"
    assert msg.sent[1] == ("text", "รอยืนยัน: เปิดไฟสีแดง (node 1)", {})  # never claims it is done
    # voice command with a side effect: nothing sent to the board yet, buttons shown instead
    assert j.board.sent == []
    confirm_text, kw = msg.sent[2][1], msg.sent[2][2]
    assert "เปิดไฟสีแดง (node 1)" in confirm_text
    ok_button = kw["reply_markup"].inline_keyboard[0][0]
    assert msg.sent[3][0] == "voice" and msg.sent[3][2].startswith(b"ID3")

    # user taps ✅
    edited = []

    async def answer():
        return None

    async def edit(text):
        edited.append(text)

    update.callback_query = SimpleNamespace(data=ok_button.callback_data, answer=answer, edit_message_text=edit)
    await on_confirm(update, context)
    assert j.board.sent[-1][1]["color"] == "red"
    assert edited[0].startswith("✅") and "บอร์ดยืนยัน" in edited[0]
    # the same button cannot be used twice
    await on_confirm(update, context)
    assert "หมดอายุ" in edited[1] and len(j.board.sent) == 1


@pytest.mark.asyncio
async def test_voice_cancel(settings):
    async def get_file():
        async def download():
            return bytearray(b"OggS...")
        return SimpleNamespace(download_as_bytearray=download)

    replies = [LLMReply("", [ToolCall("c1", "set_led", {"color": "off"})]), LLMReply("รอยืนยันครับ")]
    j, msg, update, context = make(settings, replies, voice=SimpleNamespace(duration=2, get_file=get_file))
    j.stt = FakeSTT("ปิดไฟ")
    await on_voice(update, context)
    button = next(m for m in msg.sent if m[0] == "text" and "reply_markup" in m[2])[2]["reply_markup"]
    edited = []

    async def noop():
        return None

    async def edit(text):
        edited.append(text)

    update.callback_query = SimpleNamespace(data=button.inline_keyboard[0][1].callback_data, answer=noop,
                                            edit_message_text=edit)
    await on_confirm(update, context)
    assert edited[0].startswith("❌") and j.board.sent == []


@pytest.mark.asyncio
async def test_allowlist_blocks_strangers(settings):
    settings.allowed_chat_ids = {1}
    j, msg, update, context = make(settings, [], text="เปิดไฟ")
    await on_text(update, context)
    assert "ไม่ได้รับอนุญาต" in msg.sent[0][1] and "42" in msg.sent[0][1]
    assert j.board.sent == []


@pytest.mark.asyncio
async def test_direct_commands(settings):
    j, msg, update, context = make(settings, [], args=["แดง", "blink"])
    await cmd_led(update, context)
    assert j.board.sent[-1][1] == {"id": "t", "action": "led", "color": "red", "mode": "blink"}
    assert "กะพริบ" in msg.sent[-1][1]
    await cmd_rules(update, context)
    assert msg.sent[-1][1] == "ยังไม่มีกฎอัตโนมัติครับ"


def test_trace_is_html_escaped():
    from jarvis.agent import AgentResult
    r = AgentResult(text="x", trace=[{"name": "set_led", "arguments": {"color": "<b>"}, "result": {"e": "a&b"}}])
    out = format_trace(r)
    assert "&lt;b&gt;" in out and "a&amp;b" in out
