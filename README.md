# 🎙️ Jarvis AIoT: ผู้ช่วย AI สั่งงานด้วยเสียงภาษาไทย ควบคุมบอร์ด Cucumber ผ่าน Telegram

> โปรเจกต์รายวิชา **CN466** · เว็บไซต์สอน: **https://chaya048.github.io/Jarvis-AIoT/**

ส่งข้อความเสียง (หรือพิมพ์) ภาษาไทยใน Telegram เช่น *"ห้องร้อนไหม ถ้าเกิน 30 องศาเปิดไฟแดงเตือนด้วย"* แล้ว Jarvis จะ
**ถอดเสียง → ให้ LLM เลือก tool → อ่านเซ็นเซอร์ / สั่งไฟ RGB บนบอร์ด / ตั้งกฎอัตโนมัติ → ตอบกลับเป็นข้อความและเสียง**

```
🎤 Telegram ──► Whisper (STT) ──► LLM + tools (Ollama/Colab) ──► REST API ◄── SQLite ◄── MQTT ◄── 🥒 Cucumber ESP32-S2
                                         │                                                   ▲
                                         └──────────── MQTT /cn466/cmd ─────────► LED ──── ack ┘
🔊 Telegram ◄── edge-tts (TTS) ◄── คำตอบภาษาไทย
```

| | |
|---|---|
| บอร์ด | Cucumber RIS (ESP32-S2) · HTS221 · BMP280 · WS2812 RGB LED |
| IoT | Mosquitto MQTT (สองทาง + ack) · FastAPI + SQLite |
| AI | LLM ที่รองรับ tool calling (`qwen2.5:3b` บน PC หรือ 7B บน Colab) · faster-whisper · edge-tts |
| UI | Telegram bot (ข้อความ, เสียง, กราฟ, `/trace` แสดงขั้นตอนของ AI) |
| เว็บสอน | Quarto → GitHub Pages (`site/`) |

## เริ่มต้นเร็ว

```bash
cp .env.example .env                 # ใส่ TELEGRAM_BOT_TOKEN จาก @BotFather
ollama pull qwen2.5:3b
docker compose up -d --build         # mosquitto + mqtt_collector + jarvis
pip install paho-mqtt && python backend/tests/simulate_sensors.py --hot   # ไม่มีบอร์ดก็ใช้บอร์ดจำลอง
```

แล้วพิมพ์ "ห้องร้อนไหม" กับบอทใน Telegram (คำสั่ง `/ai` ใช้ดูสถานะทุกส่วน)

บอร์ดจริง: `cp firmware/include/secrets.example.h firmware/include/secrets.h` → ใส่ Wi-Fi → `cd firmware && pio run -t upload`

## โครงสร้าง

```
backend/
  jarvis/                 ⭐ AI agent + Telegram bot
    jarvis/agent.py         agent loop + guardrails (nudge, number check, Chinese filter)
    jarvis/tools.py         tools ที่ LLM เรียกได้ (schema + handler ที่ตรวจอาร์กิวเมนต์)
    jarvis/llm.py           client ของ Ollama / OpenAI-compatible
    jarvis/actuator.py      ส่งคำสั่ง MQTT + รอ ack จากบอร์ด
    jarvis/rules.py         กฎอัตโนมัติ (edge trigger + hysteresis)
    jarvis/speech.py        Whisper STT + ตัวแก้คำ + edge-tts
    jarvis/fallback.py      โหมดสำรองแบบ keyword เมื่อ LLM ล่ม
    jarvis/bot.py, cli.py   Telegram / terminal
    jarvis/evaluate.py      ชุดทดสอบความแม่นของโมเดล
    jarvis/speech_eval.py   ทดสอบเสียงไปกลับ (TTS → STT)
    tests/                  unit tests (pytest, 54 ข้อ)
  mqtt_collector/         MQTT → SQLite + REST API (/items, /nodes, /history)
  mqtt_broker/            mosquitto.conf
  tests/simulate_sensors.py   บอร์ดจำลอง (protocol เดียวกับ firmware)
  telebot/                บอทเดิมจากใบงานก่อน (ไม่ใช้แล้ว)
firmware/                 PlatformIO ESP32-S2 (sensors, MQTT command/ack, RGB LED)
notebooks/jarvis_colab.ipynb   รัน LLM บน Colab + Cloudflare tunnel
site/                     เว็บไซต์สอน (Quarto)
```

## ทดสอบ

```bash
cd backend/jarvis
pip install -r requirements.txt pytest pytest-asyncio
pytest -q                                   # unit tests
python -m jarvis.evaluate qwen2.5:3b        # ความแม่นของ agent (บอร์ดปลอม)
python -m jarvis.speech_eval small          # ความแม่นของการถอดเสียง
python -m jarvis.cli "ห้องร้อนไหม"            # คุยใน terminal (ต้องมี backend รันอยู่)
```

ผลล่าสุดบน RTX 3050 4 GB + i5-11400H: agent **29/29** (16 ข้อหลัก + 10 ข้อ held-out + 3 ข้อบอร์ดดับ) · **~1 วินาที/คำสั่ง** · Whisper small CER **6.7%** (หลังแก้คำ, เสียงสังเคราะห์) — รายละเอียดและข้อจำกัดในบทที่ 8 ของเว็บ

## Deploy เว็บไซต์

1. (ตั้งค่าแล้ว) URL ของ repo อยู่ใน `site/_quarto.yml` และ `site/_variables.yml`
2. push ขึ้น GitHub แล้วไปที่ **Settings → Pages → Source: GitHub Actions**
3. workflow `.github/workflows/pages.yml` จะ render `site/` แล้ว deploy ให้เอง

## ความปลอดภัย

- secrets อยู่ใน `.env` และ `firmware/include/secrets.h` (git-ignored) **ห้าม commit**
- ⚠️ token ของบอทเคยอยู่ในโค้ดของใบงานเดิม ให้ออก token ใหม่ด้วย @BotFather → `/revoke` ก่อนเปิด repo เป็น public
- ตั้ง `ALLOWED_CHAT_IDS` เพื่อจำกัดคนที่สั่งบอร์ดได้

## License
โค้ด MIT · เนื้อหาเว็บ CC BY 4.0
