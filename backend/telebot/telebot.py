#!/usr/bin/env python
# pylint: disable=unused-argument
"""
Telegram Bot for Cucumber ESP32-S2 IoT Environmental Monitoring System.
Interacts with the REST API backend to report temperature, humidity, and pressure.
"""

import logging
import os
import re
import httpx
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo, MenuButtonWebApp
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
REST_API_URL = os.environ.get("REST_API_URL", "http://localhost:5000").rstrip("/")
MINI_APP_URL = os.environ.get("MINI_APP_URL", "").strip()
try:
    DEFAULT_NODE = int(os.environ.get("DEFAULT_NODE", "1"))
except (ValueError, TypeError):
    DEFAULT_NODE = 1

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


def is_valid_number(val) -> bool:
    """Check if a value is a valid numeric reading (int or float, not bool)."""
    return isinstance(val, (int, float)) and not isinstance(val, bool)


async def fetch_sensor_data(node_id: int):
    """Fetch sensor data from the backend REST API."""
    url = f"{REST_API_URL}/items/{node_id}"
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            response = await client.get(url)
            if response.status_code == 200:
                try:
                    return response.json(), None
                except ValueError as err:
                    return None, f"Invalid JSON received from REST API: {err}"
            # Fallback to /data/{node_id} if /items wasn't available
            alt_url = f"{REST_API_URL}/data/{node_id}"
            alt_resp = await client.get(alt_url)
            if alt_resp.status_code == 200:
                try:
                    return alt_resp.json(), None
                except ValueError as err:
                    return None, f"Invalid JSON received from REST API: {err}"
            return None, f"HTTP Error {alt_resp.status_code}: {alt_resp.text}"
    except httpx.RequestError as exc:
        return None, f"Connection error to REST API ({REST_API_URL}): {exc}"


async def fetch_nodes():
    """Fetch all active nodes and their latest readings from the REST API."""
    url = f"{REST_API_URL}/nodes"
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            response = await client.get(url)
            if response.status_code == 200:
                try:
                    return response.json(), None
                except ValueError as err:
                    return None, f"Invalid JSON received from REST API: {err}"
            return None, f"HTTP Error {response.status_code}: {response.text}"
    except httpx.RequestError as exc:
        return None, f"Connection error to REST API ({REST_API_URL}): {exc}"


def parse_node_arg(context: ContextTypes.DEFAULT_TYPE = None, update: Update = None) -> int:
    """Parse optional node_id argument from command args or message text, default to DEFAULT_NODE."""
    if context and getattr(context, "args", None) and len(context.args) > 0:
        args = list(context.args)
        if len(args) >= 2 and str(args[0]).lower() in ("node", "node_id", "id"):
            args = args[1:]
        arg_str = str(args[0]).strip()
        try:
            val = int(arg_str)
            return val if val > 0 else DEFAULT_NODE
        except (ValueError, TypeError):
            pass

        if not arg_str.startswith("-"):
            cleaned = "".join(c for c in arg_str if c.isdigit())
            if cleaned:
                try:
                    val = int(cleaned)
                    if val > 0:
                        return val
                except (ValueError, TypeError):
                    pass

    if update and update.effective_message and isinstance(getattr(update.effective_message, "text", None), str):
        text = update.effective_message.text.strip()
        m = re.search(r'(?:node\s*[:=#]?\s*|#\s*)(\d+)', text, re.IGNORECASE)
        if m:
            try:
                val = int(m.group(1))
                if val > 0:
                    return val
            except (ValueError, TypeError):
                pass
        m2 = re.search(r'\b(\d+)\b', text)
        if m2:
            try:
                val = int(m2.group(1))
                if val > 0:
                    return val
            except (ValueError, TypeError):
                pass

    return DEFAULT_NODE



async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a message when the command /start is issued."""
    message = update.effective_message
    if not message:
        return
    user = update.effective_user
    first_name = user.first_name if user and user.first_name else "User"
    welcome_text = (
        f"🌿 *Welcome {first_name} to Cucumber ESP32-S2 Bot!*\n\n"
        "This bot provides real-time environmental data collected by "
        "the Cucumber ESP32-S2 board (HTS221 & BMP280 sensors) via MQTT & REST API.\n\n"
        "📋 *Available Commands:*\n"
        "🚀 `/app` - เปิดดูข้อมูลเซ็นเซอร์บน Telegram Mini App (HTML/CSS/JS UI)\n"
        "📊 `/data [node]` - รับคำสั่ง /data แล้วไปดึงข้อมูลจาก Cucumber ผ่าน REST API มาแสดงผล\n"
        "📡 `/nodes` - List all detected nodes & latest metrics\n"
        "⚙️ `/status` - Check backend REST API status\n"
        "🌐 `/seturl [url]` - กำหนด URL ของ Telegram Mini App (Dev Tunnels / ngrok)\n"
        "🖥 `/server` - Show backend server & dynamic discovery configuration\n"
        "ℹ️ `/help` - Show command help\n\n"
        "💡 _Tip: You can query a specific node by adding its ID, e.g._ `/data 1` or `/data 2`"
    )

    markup = None
    if MINI_APP_URL:
        btn = InlineKeyboardButton("📊 เปิดดูเซนเซอร์บน Mini App", web_app=WebAppInfo(url=MINI_APP_URL))
        markup = InlineKeyboardMarkup([[btn]])

    try:
        await message.reply_markdown(welcome_text, reply_markup=markup)
    except Exception:
        await message.reply_text(
            welcome_text.replace("*", "").replace("`", "").replace("_", ""),
            reply_markup=markup
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a message when the command /help is issued."""
    message = update.effective_message
    if not message:
        return
    help_text = (
        "📖 *Cucumber ESP32-S2 Bot Commands*\n\n"
        "• `/app` หรือ `/miniapp` - เปิดดู Telegram Mini App (HTML/CSS/JS UI) ในแชท\n"
        "• `/data [node]` - รับคำสั่ง /data แล้วไปดึงข้อมูลจาก Cucumber ผ่าน REST API มาแสดงผล (default node: 1)\n"
        "• `/nodes` - List all active nodes and latest metrics in the database\n"
        "• `/status` - Check connectivity to backend REST API\n"
        "• `/seturl [url]` - กำหนดหรือเปลี่ยน URL ของ Telegram Mini App\n"
        "• `/server` - Show backend server & dynamic discovery configuration\n"
        "• `/help` - Display this help guide\n\n"
        f"⚙️ *Current Backend:* `{REST_API_URL}`\n"
        f"📍 *Default Node:* `{DEFAULT_NODE}`\n"
        f"🌐 *Mini App URL:* `{MINI_APP_URL or 'ยังไม่ตั้งค่า'}`"
    )
    markup = None
    if MINI_APP_URL:
        btn = InlineKeyboardButton("📊 เปิดดูผ่าน Mini App", web_app=WebAppInfo(url=MINI_APP_URL))
        markup = InlineKeyboardMarkup([[btn]])

    try:
        await message.reply_markdown(help_text, reply_markup=markup)
    except Exception:
        await message.reply_text(help_text.replace("*", "").replace("`", ""), reply_markup=markup)


async def app_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send Telegram Mini App button to open sensor dashboard directly in Telegram."""
    global MINI_APP_URL
    message = update.effective_message
    if not message:
        return

    if MINI_APP_URL:
        btn = InlineKeyboardButton("📊 เปิดดูเซนเซอร์บน Mini App (Live UI)", web_app=WebAppInfo(url=MINI_APP_URL))
        markup = InlineKeyboardMarkup([[btn]])
        await message.reply_markdown(
            "🚀 *Cucumber IoT Telegram Mini App (ใบงานที่ 9)*\n\n"
            "แตะปุ่มด้านล่างเพื่อเปิดหน้าต่างแสดงผลเซ็นเซอร์ (HTML/CSS/JS) แบบ Real-time ทันทีใน Telegram:",
            reply_markup=markup
        )
    else:
        await message.reply_markdown(
            "⚠️ *ยังไม่ได้กำหนด URL ของ Telegram Mini App*\n\n"
            "วิธีเปิดใช้งาน:\n"
            "1. ทำ Port Forwarding พอร์ต `5000` ไปยัง HTTPS (ผ่าน VS Code Dev Tunnels `devtunnels.ms` หรือ ngrok)\n"
            "2. สั่งตั้งค่า URL ในแชทนี้ได้ทันที เช่น:\n"
            "`/seturl https://xxxx.devtunnels.ms/miniapp`\n\n"
            "เมื่อตั้งค่าแล้ว ปุ่มเมนู Mini App จะเปิดใช้งานทันทีครับ!"
        )


async def seturl_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Dynamically set the Mini App HTTPS URL and configure chat Menu Button."""
    global MINI_APP_URL
    message = update.effective_message
    if not message:
        return

    args = context.args
    if not args:
        current_str = f"`{MINI_APP_URL}`" if MINI_APP_URL else "_ยังไม่ตั้งค่า_"
        await message.reply_markdown(
            f"ℹ️ *สถานะ Mini App URL ปัจจุบัน:* {current_str}\n\n"
            "พิมพ์คำสั่งเพื่อตั้งค่า URL ใหม่:\n"
            "`/seturl https://<your-domain>/miniapp`"
        )
        return

    new_url = args[0].strip()
    if not new_url.startswith("https://") and not new_url.startswith("http://"):
        new_url = "https://" + new_url

    # Ensure path ends with /miniapp or /dashboard if root domain passed
    if "/" not in new_url.replace("https://", "").replace("http://", ""):
        new_url = new_url.rstrip("/") + "/miniapp"

    MINI_APP_URL = new_url
    logger.info("Updated MINI_APP_URL to: %s", MINI_APP_URL)

    # Try updating Telegram chat menu button so user sees persistent "📊 Mini App" button
    try:
        await context.bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="📊 Mini App", web_app=WebAppInfo(url=MINI_APP_URL))
        )
    except Exception as exc:
        logger.warning("Could not set chat menu button: %s", exc)

    btn = InlineKeyboardButton("🚀 ทดสอบเปิด Mini App ตอนนี้", web_app=WebAppInfo(url=MINI_APP_URL))
    markup = InlineKeyboardMarkup([[btn]])
    await message.reply_markdown(
        f"✅ *บันทึก URL ของ Mini App เรียบร้อยแล้ว!*\n\n"
        f"🌐 URL: `{MINI_APP_URL}`\n"
        f"ปุ่มเมนูด้านล่างถูกตั้งค่าเป็น Mini App เรียบร้อยแล้ว แตะปุ่มด้านล่างเพื่อทดสอบได้เลยครับ:",
        reply_markup=markup
    )


async def data_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Handle /data command:
    รับคำสั่ง /data แล้วไปดึงข้อมูลจาก Cucumber ผ่าน REST API มาแสดงผล
    Fetches temperature, humidity, and pressure from the REST API and displays them.
    """
    message = update.effective_message
    if not message:
        return

    node_id = parse_node_arg(context, update)
    data, error = await fetch_sensor_data(node_id)
    if error:
        await message.reply_text(f"⚠️ Could not fetch data from REST API: {error}")
        return

    if not isinstance(data, dict):
        await message.reply_text("⚠️ Invalid data format received from backend REST API.")
        return

    temp = data.get("temp")
    humidity = data.get("humidity")
    pressure = data.get("pressure")
    ts = data.get("timestamp")

    if temp is None and humidity is None and pressure is None:
        await message.reply_text(
            f"ℹ️ Node {node_id} found in REST API, but no sensor readings have been recorded yet.\n"
            "Make sure the Cucumber ESP32-S2 is connected and publishing to MQTT."
        )
        return

    temp_str = f"{temp:.2f} °C" if is_valid_number(temp) else "N/A"
    humidity_str = f"{humidity:.2f} %" if is_valid_number(humidity) else "N/A"
    pressure_str = f"{pressure:.2f} hPa" if is_valid_number(pressure) else "N/A"
    time_line = f"\n🕒 *Recorded:* `{ts}`" if ts else ""
    time_plain = f"\n🕒 Recorded: {ts}" if ts else ""

    msg = (
        f"📊 *Cucumber Environment Data (Node {data.get('item_id', node_id)})*\n"
        f"*(ดึงข้อมูลผ่าน REST API)*\n\n"
        f"🌡 *Temperature:* {temp_str}\n"
        f"💧 *Humidity:* {humidity_str}\n"
        f"🧭 *Pressure:* {pressure_str}"
        f"{time_line}"
    )

    markup = None
    if MINI_APP_URL:
        btn = InlineKeyboardButton("📱 เปิดดูผ่าน Mini App (Real-time)", web_app=WebAppInfo(url=MINI_APP_URL))
        markup = InlineKeyboardMarkup([[btn]])

    try:
        await message.reply_markdown(msg, reply_markup=markup)
    except Exception:
        plain_msg = (
            f"📊 Cucumber Environment Data (Node {data.get('item_id', node_id)})\n"
            f"(ดึงข้อมูลผ่าน REST API)\n\n"
            f"🌡 Temperature: {temp_str}\n"
            f"💧 Humidity: {humidity_str}\n"
            f"🧭 Pressure: {pressure_str}"
            f"{time_plain}"
        )
        await message.reply_text(plain_msg, reply_markup=markup)



async def nodes_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Handle /nodes command:
    List all detected nodes in the database with their latest readings and timestamps.
    """
    message = update.effective_message
    if not message:
        return

    data, error = await fetch_nodes()
    if error:
        await message.reply_text(f"⚠️ Could not fetch nodes from REST API: {error}")
        return

    nodes_list = []
    if isinstance(data, dict):
        nodes_list = data.get("nodes", [])
    elif isinstance(data, list):
        nodes_list = data

    if not nodes_list:
        await message.reply_text(
            "ℹ️ No nodes detected in the database yet.\n"
            "Ensure at least one Cucumber ESP32-S2 board is powered on and publishing sensor data."
        )
        return

    md_lines = [f"📡 *Active Environmental Nodes ({len(nodes_list)} detected)*\n"]
    plain_lines = [f"📡 Active Environmental Nodes ({len(nodes_list)} detected)\n"]

    for item in nodes_list:
        node_id = item.get("node", "?")
        temp = item.get("temp")
        hum = item.get("humidity")
        press = item.get("pressure")
        ts = item.get("timestamp") or "N/A"

        temp_str = f"{temp:.2f} °C" if is_valid_number(temp) else "N/A"
        hum_str = f"{hum:.2f} %" if is_valid_number(hum) else "N/A"
        press_str = f"{press:.2f} hPa" if is_valid_number(press) else "N/A"

        md_lines.append(
            f"🟢 *Node {node_id}:*\n"
            f"• 🌡 Temp: `{temp_str}`\n"
            f"• 💧 Humidity: `{hum_str}`\n"
            f"• 🧭 Pressure: `{press_str}`\n"
            f"• 🕒 Recorded: `{ts}`\n"
        )
        plain_lines.append(
            f"🟢 Node {node_id}:\n"
            f"• Temp: {temp_str}\n"
            f"• Humidity: {hum_str}\n"
            f"• Pressure: {press_str}\n"
            f"• Recorded: {ts}\n"
        )

    msg_md = "\n".join(md_lines)
    msg_plain = "\n".join(plain_lines)

    try:
        await message.reply_markdown(msg_md)
    except Exception:
        await message.reply_text(msg_plain)


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Check backend REST API connectivity and active nodes."""
    message = update.effective_message
    if not message:
        return
    root_url = f"{REST_API_URL}/"
    node_id = parse_node_arg(context, update)
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            resp = await client.get(root_url)
            if resp.status_code == 200:
                item_resp = await client.get(f"{REST_API_URL}/items/{node_id}")
                item_info = {}
                if item_resp.status_code == 200:
                    try:
                        parsed = item_resp.json()
                        if isinstance(parsed, dict):
                            item_info = parsed
                    except ValueError:
                        pass
                temp = item_info.get("temp")
                humidity = item_info.get("humidity")
                pressure = item_info.get("pressure")
                has_data = any(is_valid_number(v) for v in (temp, humidity, pressure))

                # Query active nodes summary
                active_nodes_str = "None"
                nodes_count = 0
                try:
                    nodes_resp = await client.get(f"{REST_API_URL}/nodes")
                    if nodes_resp.status_code == 200:
                        n_data = nodes_resp.json()
                        n_list = n_data.get("nodes", [])
                        nodes_count = len(n_list)
                        if nodes_count > 0:
                            active_nodes_str = ", ".join(f"Node {n.get('node')}" for n in n_list)
                except Exception:
                    pass

                status_msg = (
                    "🟢 *Backend REST API: ONLINE*\n"
                    f"🌐 *URL:* `{REST_API_URL}`\n"
                    f"📡 *Active Nodes:* `{nodes_count} detected` ({active_nodes_str})\n"
                    f"📍 *Target Node ({node_id}) Status:* "
                    + ("Data Available ✅" if has_data else "Waiting for MQTT data ⏳")
                )
                if has_data:
                    temp_str = f"{temp:.2f} °C" if is_valid_number(temp) else "N/A"
                    humid_str = f"{humidity:.2f} %" if is_valid_number(humidity) else "N/A"
                    press_str = f"{pressure:.2f} hPa" if is_valid_number(pressure) else "N/A"
                    status_msg += (
                        f"\n• Temp: {temp_str}\n"
                        f"• Humidity: {humid_str}\n"
                        f"• Pressure: {press_str}"
                    )
                try:
                    await message.reply_markdown(status_msg)
                except Exception:
                    await message.reply_text(status_msg.replace("*", "").replace("`", ""))
            else:
                await message.reply_text(f"⚠️ Backend returned HTTP {resp.status_code}")
    except httpx.RequestError as exc:
        await message.reply_text(f"❌ Backend offline or unreachable at `{REST_API_URL}`: {exc}")


async def server_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Check backend server status and dynamic LAN IPv4 discovery info."""
    message = update.effective_message
    if not message:
        return
    discovery_url = f"{REST_API_URL}/discovery"
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            resp = await client.get(discovery_url)
            if resp.status_code == 200:
                info = resp.json()
                srv_msg = (
                    "🖥 *Server & Discovery Configuration*\n\n"
                    f"• Service: `{info.get('service', 'cn466_server')}`\n"
                    f"• Status: `Online 🟢`\n"
                    f"• REST API URL: `{REST_API_URL}`\n"
                    f"• MQTT Port: `{info.get('mqtt_port', 1883)}`\n"
                    f"• REST Port: `{info.get('rest_port', 5000)}`\n"
                    f"• UDP Discovery Port: `5005`\n\n"
                    "💡 *ESP32 Auto-Discovery:*\n"
                    "The Cucumber ESP32-S2 automatically probes UDP port 5005 to discover "
                    "this server IP across Wi-Fi networks (Building A, Building B, Hotspots) without firmware rebuilds."
                )
                try:
                    await message.reply_markdown(srv_msg)
                except Exception:
                    await message.reply_text(srv_msg.replace("*", "").replace("`", ""))
            else:
                await message.reply_text(f"⚠️ Server returned HTTP {resp.status_code}")
    except httpx.RequestError as exc:
        await message.reply_text(f"❌ Server unreachable at `{REST_API_URL}`: {exc}")


async def echo_or_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle text messages with helpful suggestions."""
    message = update.effective_message
    if not message or not message.text:
        return
    text = message.text.strip().lower()

    if "data" in text or "temp" in text or "humid" in text or "press" in text or "env" in text:
        await data_command(update, context)
    elif "app" in text or "mini" in text or "web" in text:
        await app_command(update, context)
    elif text in ("nodes", "/nodes", "list nodes", "all nodes", "show nodes") or (
        "node" in text and not any(c.isdigit() for c in text)
    ):
        await nodes_command(update, context)
    elif "node" in text and any(c.isdigit() for c in text):
        await data_command(update, context)
    elif "status" in text:
        await status_command(update, context)
    elif "server" in text:
        await server_command(update, context)
    else:
        await message.reply_text(
            f"Received: \"{message.text}\"\n"
            "Type /app to open the Mini App, /data for readings, /nodes for all nodes, or /help for all commands."
        )


async def post_init(app: Application) -> None:
    """Configure default Chat Menu Button to open Mini App if URL configured."""
    if MINI_APP_URL:
        try:
            await app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="📊 Mini App", web_app=WebAppInfo(url=MINI_APP_URL))
            )
            logger.info("Configured default Chat Menu Button to: %s", MINI_APP_URL)
        except Exception as exc:
            logger.warning("Could not set initial chat menu button: %s", exc)


def main() -> None:
    """Start the bot."""
    logger.info("Starting Telegram Bot with REST API URL: %s", REST_API_URL)
    application = Application.builder().token(TOKEN).post_init(post_init).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("app", app_command))
    application.add_handler(CommandHandler("miniapp", app_command))
    application.add_handler(CommandHandler("seturl", seturl_command))
    application.add_handler(CommandHandler("data", data_command))
    application.add_handler(CommandHandler("nodes", nodes_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("server", server_command))

    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo_or_help))

    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()