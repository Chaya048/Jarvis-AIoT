"""Telegram front-end for Jarvis: text and voice messages in, text/voice/chart replies out."""

from __future__ import annotations

import html
import io
import json
import logging
import time
import uuid
from dataclasses import dataclass

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler,
                          filters)

from . import fallback
from .actuator import LED_COLORS, BoardLink
from .agent import Agent, AgentResult
from .config import Settings, load_settings
from .llm import LLMClient
from .rules import RuleEngine, RuleStore
from .sensors import SensorAPI
from .speech import SpeechToText, TextToSpeech
from .tools import ToolContext, run_tool

log = logging.getLogger("jarvis")


@dataclass
class ChatPrefs:
    voice_reply: bool
    trace: bool


class Jarvis:
    """Wires all services together. Also used by the CLI, so it has no Telegram dependency."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.sensors = SensorAPI(settings.rest_api_url, settings.stale_after_s)
        self.board = BoardLink(settings.mqtt_host, settings.mqtt_port, settings.cmd_topic_prefix,
                               settings.ack_topic_prefix, settings.ack_timeout_s)
        self.rules = RuleStore(settings.data_dir)
        self.llm = LLMClient(settings.llm_api, settings.llm_url, settings.llm_model, settings.llm_api_key,
                             settings.llm_timeout_s, settings.llm_temperature, settings.llm_num_ctx)
        self.agent = Agent(self.llm, settings)
        self.stt = SpeechToText(settings.whisper_model, settings.whisper_device,
                                settings.whisper_compute_type, settings.whisper_language)
        self.tts = TextToSpeech(settings.tts_engine, settings.tts_voice)
        self.prefs: dict[int, ChatPrefs] = {}
        self.pending: dict[str, dict] = {}  # confirmation id -> queued action

    def ctx(self, chat_id: int, confirm: bool = False) -> ToolContext:
        return ToolContext(chat_id, self.settings, self.sensors, self.board, self.rules, confirm_actions=confirm)

    def pref(self, chat_id: int) -> ChatPrefs:
        if chat_id not in self.prefs:
            self.prefs[chat_id] = ChatPrefs(self.settings.voice_reply_default, self.settings.trace_default)
        return self.prefs[chat_id]

    async def ask(self, chat_id: int, text: str, confirm: bool = False) -> AgentResult:
        return await self.agent.run(self.ctx(chat_id, confirm), text)

    def queue(self, chat_id: int, name: str, args: dict, summary: str) -> str:
        now = time.time()
        for key in [k for k, v in self.pending.items() if now - v["at"] > self.settings.confirm_timeout_s]:
            del self.pending[key]
        pid = uuid.uuid4().hex[:10]
        self.pending[pid] = {"chat_id": chat_id, "name": name, "args": args, "summary": summary, "at": now}
        return pid


# ------------------------------------------------------------------ formatting

def format_trace(result: AgentResult) -> str | None:
    if not result.trace and not result.used_fallback:
        return None
    lines = ["🧠 <b>สิ่งที่ AI ทำ</b>"]
    if result.used_fallback:
        lines.append(f"⚠️ ใช้โหมดสำรอง (keyword) เพราะ: {html.escape(result.fallback_reason)}")
    for i, step in enumerate(result.trace, 1):
        args = ", ".join(f"{k}={v!r}" for k, v in step["arguments"].items())
        res = json.dumps(step["result"], ensure_ascii=False, default=str)
        if len(res) > 300:
            res = res[:300] + "…"
        lines.append(f"{i}. 🔧 <code>{html.escape(step['name'])}({html.escape(args)})</code>\n"
                     f"   ↳ <code>{html.escape(res)}</code>")
    lines.append(f"⏱ {result.elapsed_s:.1f} s · LLM calls: {result.llm_calls}")
    return "\n".join(lines)


# ------------------------------------------------------------------ handlers

def _jarvis(context: ContextTypes.DEFAULT_TYPE) -> Jarvis:
    return context.application.bot_data["jarvis"]


async def _allowed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    allowed = _jarvis(context).settings.allowed_chat_ids
    chat = update.effective_chat
    if not allowed or (chat and chat.id in allowed):
        return True
    if update.effective_message:
        await update.effective_message.reply_text(
            f"⛔ แชทนี้ยังไม่ได้รับอนุญาตให้สั่งงานบอร์ด\nchat id ของคุณคือ {chat.id if chat else '?'} "
            "(ให้ผู้ดูแลเพิ่มใน ALLOWED_CHAT_IDS)")
    return False


async def _reply_result(update: Update, context: ContextTypes.DEFAULT_TYPE, result: AgentResult,
                        voice: bool) -> None:
    j = _jarvis(context)
    msg = update.effective_message
    chat_id = update.effective_chat.id
    if j.pref(chat_id).trace:
        trace = format_trace(result)
        if trace:
            await msg.reply_text(trace, parse_mode=ParseMode.HTML)
    for png, caption in result.photos:
        await msg.reply_photo(photo=io.BytesIO(png), caption=caption)
    await msg.reply_text(result.text)
    for name, args, summary in result.pending:
        pid = j.queue(chat_id, name, args, summary)
        buttons = InlineKeyboardMarkup([[InlineKeyboardButton("✅ ยืนยัน", callback_data=f"ok:{pid}"),
                                         InlineKeyboardButton("❌ ยกเลิก", callback_data=f"no:{pid}")]])
        await msg.reply_text(f"🛡️ สั่งด้วยเสียง ขอยืนยันก่อนทำ:\n{summary}", reply_markup=buttons)
    if voice:
        await context.bot.send_chat_action(chat_id, ChatAction.RECORD_VOICE)
        audio = await j.tts.synthesize(result.text)
        if audio:
            await msg.reply_voice(voice=io.BytesIO(audio), filename="jarvis.mp3")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _allowed(update, context):
        return
    j = _jarvis(context)
    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
    result = await j.ask(chat_id, update.effective_message.text)
    await _reply_result(update, context, result, voice=j.pref(chat_id).voice_reply)


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _allowed(update, context):
        return
    j = _jarvis(context)
    msg = update.effective_message
    chat_id = update.effective_chat.id
    media = msg.voice or msg.audio
    if media.duration and media.duration > 60:
        await msg.reply_text("ข้อความเสียงยาวเกินไปครับ (สูงสุด 60 วินาที)")
        return
    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
    tg_file = await media.get_file()
    audio = bytes(await tg_file.download_as_bytearray())
    try:
        text = await j.stt.transcribe(audio)
    except Exception as exc:
        log.exception("STT failed")
        await msg.reply_text(f"ถอดเสียงไม่สำเร็จ: {exc}")
        return
    if not text:
        await msg.reply_text("ไม่ได้ยินเสียงพูดเลยครับ ลองพูดใหม่อีกครั้ง")
        return
    await msg.reply_text(f"🗣️ ได้ยินว่า: “{text}”")
    result = await j.ask(chat_id, text, confirm=j.settings.confirm_voice_actions)
    await _reply_result(update, context, result, voice=True)


async def on_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """✅/❌ buttons under a queued voice action."""
    query = update.callback_query
    await query.answer()
    if not await _allowed(update, context):
        return
    j = _jarvis(context)
    decision, _, pid = (query.data or "").partition(":")
    item = j.pending.pop(pid, None)
    chat_id = update.effective_chat.id
    if not item or item["chat_id"] != chat_id or time.time() - item["at"] > j.settings.confirm_timeout_s:
        await query.edit_message_text("⌛ คำขอนี้หมดอายุแล้ว สั่งใหม่อีกครั้งได้เลยครับ")
        return
    if decision != "ok":
        await query.edit_message_text(f"❌ ยกเลิกแล้ว: {item['summary']}")
        return
    result = await run_tool(j.ctx(chat_id), item["name"], item["args"])
    await query.edit_message_text(f"✅ {item['summary']}\n{fallback.compose(item['name'], result)}")


HELP_TEXT = """🤖 Jarvis – ผู้ช่วย AI ดูแลห้องด้วยบอร์ด Cucumber

พิมพ์หรือ 🎙️ ส่งข้อความเสียงภาษาไทยได้เลย เช่น
• ห้องร้อนไหม / ตอนนี้ความชื้นเท่าไหร่
• เปิดไฟสีฟ้า / ปิดไฟ / ไฟแดงกะพริบ
• ขอกราฟอุณหภูมิ 30 นาทีล่าสุด
• ถ้าอุณหภูมิเกิน 30 องศา ให้เปิดไฟแดง
• มีกฎอะไรบ้าง / ลบกฎข้อ 1

คำสั่งลัด (ไม่ใช้ AI)
/data [node] – ค่าล่าสุด · /nodes – ทุกบอร์ด · /graph [นาที]
/led <สี> [blink] – สั่งไฟ · /ping – บอร์ดออนไลน์ไหม
/rules – ดูกฎ · /delrule <id> – ลบกฎ
/voice on|off – ตอบเป็นเสียงเมื่อพิมพ์
/trace on|off – แสดงขั้นตอนที่ AI เรียก tool
/reset – ล้างความจำบทสนทนา · /ai – สถานะระบบ"""


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP_TEXT)


async def _direct(update: Update, context: ContextTypes.DEFAULT_TYPE, name: str, args: dict) -> None:
    if not await _allowed(update, context):
        return
    j = _jarvis(context)
    ctx = j.ctx(update.effective_chat.id)
    result = await run_tool(ctx, name, args)
    for png, caption in ctx.photos:
        await update.effective_message.reply_photo(photo=io.BytesIO(png), caption=caption)
    await update.effective_message.reply_text(fallback.compose(name, result))


def _arg_int(context, idx: int = 0) -> int | None:
    try:
        return int(context.args[idx])
    except (IndexError, ValueError, TypeError):
        return None


async def cmd_data(update, context):
    n = _arg_int(context)
    await _direct(update, context, "get_current_readings", {"node": n} if n else {})


async def cmd_nodes(update, context):
    await _direct(update, context, "list_nodes", {})


async def cmd_graph(update, context):
    await _direct(update, context, "plot_history", {"minutes": _arg_int(context) or 60})


async def cmd_ping(update, context):
    n = _arg_int(context)
    await _direct(update, context, "ping_board", {"node": n} if n else {})


async def cmd_led(update, context):
    args = [a.lower() for a in context.args or []]
    if not args:
        await update.effective_message.reply_text(f"ใช้: /led <สี> [blink]\nสี: {', '.join(LED_COLORS)}")
        return
    color = fallback._find(args[0], fallback.COLOR_WORDS) or args[0]
    mode = "blink" if "blink" in args[1:] else "solid"
    await _direct(update, context, "set_led", {"color": color, "mode": mode})


async def cmd_rules(update, context):
    await _direct(update, context, "list_rules", {})


async def cmd_delrule(update, context):
    rid = _arg_int(context)
    if rid is None:
        await update.effective_message.reply_text("ใช้: /delrule <id>  (ดู id ได้จาก /rules)")
        return
    await _direct(update, context, "delete_rule", {"rule_id": rid})


async def _toggle(update, context, attr: str, label: str):
    j = _jarvis(context)
    p = j.pref(update.effective_chat.id)
    arg = (context.args or [""])[0].lower()
    value = (not getattr(p, attr)) if arg not in ("on", "off") else arg == "on"
    setattr(p, attr, value)
    await update.effective_message.reply_text(f"{label}: {'เปิด ✅' if value else 'ปิด'}")


async def cmd_voice(update, context):
    await _toggle(update, context, "voice_reply", "ตอบกลับเป็นเสียงเมื่อพิมพ์")


async def cmd_trace(update, context):
    await _toggle(update, context, "trace", "แสดงขั้นตอนการทำงานของ AI")


async def cmd_reset(update, context):
    _jarvis(context).agent.reset(update.effective_chat.id)
    await update.effective_message.reply_text("ล้างความจำบทสนทนาแล้วครับ 🧹")


async def cmd_ai(update, context):
    j = _jarvis(context)
    s = j.settings
    llm_ok, llm_msg = await j.llm.health()
    rest_ok = await j.sensors.health()
    lines = [
        "⚙️ สถานะระบบ Jarvis",
        f"• LLM: {'🟢' if llm_ok else '🔴'} {s.llm_model} @ {s.llm_url} ({s.llm_api}) {'' if llm_ok else llm_msg}",
        f"• REST API: {'🟢' if rest_ok else '🔴'} {s.rest_api_url}",
        f"• MQTT: {'🟢' if j.board.connected else '🔴'} {s.mqtt_host}:{s.mqtt_port}",
        f"• STT: faster-whisper {s.whisper_model} ({s.whisper_language})",
        f"• TTS: {s.tts_engine} / {s.tts_voice}",
        f"• chat id: {update.effective_chat.id}",
    ]
    await update.effective_message.reply_text("\n".join(lines))


async def check_rules_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    engine: RuleEngine = context.application.bot_data["rule_engine"]
    try:
        await engine.check_once()
    except Exception:
        log.exception("rule check failed")


COMMANDS = [
    ("start", "เริ่มต้นและวิธีใช้"), ("help", "วิธีใช้"), ("data", "ค่าเซ็นเซอร์ล่าสุด"),
    ("nodes", "บอร์ดทั้งหมด"), ("graph", "กราฟย้อนหลัง"), ("led", "สั่งไฟ LED"), ("ping", "เช็กบอร์ดออนไลน์"),
    ("rules", "ดูกฎอัตโนมัติ"), ("delrule", "ลบกฎ"), ("voice", "เปิด/ปิดตอบเป็นเสียง"),
    ("trace", "เปิด/ปิดแสดงขั้นตอน AI"), ("reset", "ล้างความจำ"), ("ai", "สถานะระบบ"),
]


async def post_init(app: Application) -> None:
    j: Jarvis = app.bot_data["jarvis"]
    j.board.start()
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS])
    ok, msg = await j.llm.health()
    log.info("LLM %s @ %s: %s", j.settings.llm_model, j.settings.llm_url, "ready" if ok else msg)


async def post_shutdown(app: Application) -> None:
    app.bot_data["jarvis"].board.stop()


def build_application(settings: Settings | None = None) -> Application:
    settings = settings or load_settings()
    if not settings.telegram_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set (copy .env.example to .env)")
    jarvis = Jarvis(settings)
    # Some networks reach api.telegram.org slowly or drop connects now and then: the 5 s default
    # connect timeout lost replies, so give every request more time.
    app = (Application.builder().token(settings.telegram_token).concurrent_updates(True)
           .connect_timeout(20).read_timeout(30).write_timeout(30).pool_timeout(20)
           .get_updates_connect_timeout(20).get_updates_read_timeout(40)
           .post_init(post_init).post_shutdown(post_shutdown).build())
    app.bot_data["jarvis"] = jarvis

    async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        log.warning("Telegram error: %s: %s", type(context.error).__name__, context.error)

    app.add_error_handler(on_error)

    async def notify(chat_id: int, text: str) -> None:
        if chat_id == 0:  # rules created from the terminal CLI have no Telegram chat
            log.info("rule notification (CLI): %s", text)
            return
        await app.bot.send_message(chat_id, text)

    app.bot_data["rule_engine"] = RuleEngine(jarvis.rules, jarvis.sensors, jarvis.board, notify)
    app.job_queue.run_repeating(check_rules_job, interval=settings.rule_check_interval_s, first=5)

    for name, fn in [("start", cmd_start), ("help", cmd_start), ("data", cmd_data), ("nodes", cmd_nodes),
                     ("graph", cmd_graph), ("led", cmd_led), ("ping", cmd_ping), ("rules", cmd_rules),
                     ("delrule", cmd_delrule), ("voice", cmd_voice), ("trace", cmd_trace),
                     ("reset", cmd_reset), ("ai", cmd_ai), ("status", cmd_ai)]:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_confirm, pattern=r"^(ok|no):"))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return app


def main() -> None:
    logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    app = build_application()
    log.info("Jarvis is starting (polling Telegram)…")
    app.run_polling(allowed_updates=Update.ALL_TYPES, bootstrap_retries=-1)


if __name__ == "__main__":
    main()
