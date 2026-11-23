"""Speech-to-text (faster-whisper, runs locally) and text-to-speech (edge-tts, gTTS fallback)."""

from __future__ import annotations

import asyncio
import io
import logging
import re
import threading

log = logging.getLogger(__name__)

# Words Whisper often mishears in this domain. Passing them as a prompt nudges the decoder.
DOMAIN_PROMPT = ("จาร์วิส อุณหภูมิ ความชื้น ความดัน องศา เปิดไฟ ปิดไฟ ไฟสีแดง สีเขียว สีน้ำเงิน สีเหลือง "
                 "กะพริบ บอร์ด โหนด กราฟ กฎ แจ้งเตือน ห้องร้อนไหม")


# Systematic Whisper mistakes measured with `python -m jarvis.speech_eval` (see lesson 8).
# Order matters: longer/more specific patterns first.
CORRECTIONS = [
    (re.compile(r"อุณห?ภูม(?!ิ)"), "อุณหภูมิ"),
    (re.compile(r"อุณภูมิ"), "อุณหภูมิ"),
    (re.compile(r"ออ?ล?ลาย|อลาย|ออนลาย"), "ออนไลน์"),
    (re.compile(r"มีก[ดด็]อะไร|มีกดอร่าย|มีก็อร่อย"), "มีกฎอะไร"),
    (re.compile(r"กด(?=ข้อ|อัตโนมัติ)"), "กฎ"),
    (re.compile(r"บอร์สอง"), "บอร์ด สอง"),   # "บอร์ด สอง" with the ส swallowed
    (re.compile(r"บอร์ส"), "บอร์ด"),
    (re.compile(r"ความชื่น"), "ความชื้น"),
    (re.compile(r"ละสุด|และสุด|แล้วสุด"), "ล่าสุด"),
]
THAI_DIGITS = {"หนึ่ง": "1", "สอง": "2", "สาม": "3", "สี่": "4", "ห้า": "5",
               "หก": "6", "เจ็ด": "7", "แปด": "8", "เก้า": "9", "สิบ": "10"}
_NUMBER_AFTER = re.compile(r"(บอร์ด|โหนด|node|ข้อ|กฎ)\s*(หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า|สิบ)")


def correct_transcript(text: str) -> str:
    """Fix systematic, domain-specific STT errors before the text reaches the agent."""
    for pattern, repl in CORRECTIONS:
        text = pattern.sub(repl, text)
    text = _NUMBER_AFTER.sub(lambda m: f"{m.group(1)} {THAI_DIGITS[m.group(2)]}", text)
    text = re.sub(r"(?<![ก-๙])สิบ(?=\s*นาที)", "10", text)
    return re.sub(r"\s+", " ", text).strip()


class SpeechToText:
    def __init__(self, model: str = "small", device: str = "auto", compute_type: str = "default",
                 language: str = "th"):
        self.model_name = model
        self.device = device
        self.compute_type = compute_type
        self.language = language or None
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                log.info("Loading Whisper model %s (device=%s) ...", self.model_name, self.device)
                try:
                    self._model = WhisperModel(self.model_name, device=self.device, compute_type=self.compute_type)
                except Exception as exc:  # e.g. CUDA libraries missing -> CPU
                    log.warning("Whisper on %s failed (%s); falling back to CPU int8", self.device, exc)
                    self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
        return self._model

    def _transcribe(self, audio: bytes | str) -> str:
        model = self._load()
        source = io.BytesIO(audio) if isinstance(audio, (bytes, bytearray)) else audio
        segments, _info = model.transcribe(source, language=self.language, beam_size=5,
                                           vad_filter=True, initial_prompt=DOMAIN_PROMPT)
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(self, audio: bytes | str, correct: bool = True) -> str:
        """`audio` = file bytes (ogg/opus from Telegram, mp3, wav...) or a path."""
        text = await asyncio.to_thread(self._transcribe, audio)
        return correct_transcript(text) if correct else text

    async def warm_up(self) -> None:
        await asyncio.to_thread(self._load)


_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")
_REPLACE = [
    ("°C", " องศาเซลเซียส"), ("°", " องศา"), ("hPa", " เฮกโตปาสคาล"), ("%", " เปอร์เซ็นต์"),
    ("node", "โหนด"), ("LED", "ไฟ"), ("led", "ไฟ"),
]


def speakable(text: str) -> str:
    """Make chat text pleasant to listen to."""
    s = _EMOJI.sub("", text)
    s = re.sub(r"[*_`#>|]", "", s)
    s = re.sub(r"https?://\S+", "", s)
    for a, b in _REPLACE:
        s = s.replace(a, b)
    s = re.sub(r"(\d)\.(\d)", r"\1 จุด \2", s)
    return re.sub(r"\s+", " ", s).strip()


class TextToSpeech:
    def __init__(self, engine: str = "edge", voice: str = "th-TH-PremwadeeNeural"):
        self.engine = engine
        self.voice = voice

    async def _edge(self, text: str, attempts: int = 3) -> bytes:
        import edge_tts

        last_exc: Exception | None = None
        for attempt in range(attempts):  # the free service sometimes drops a request
            try:
                buf = bytearray()
                async for chunk in edge_tts.Communicate(text, self.voice).stream():
                    if chunk["type"] == "audio":
                        buf.extend(chunk["data"])
                if buf:
                    return bytes(buf)
                last_exc = RuntimeError("edge-tts returned no audio")
            except Exception as exc:
                last_exc = exc
            await asyncio.sleep(0.8 * (attempt + 1))
        raise last_exc

    def _gtts(self, text: str) -> bytes:
        from gtts import gTTS

        out = io.BytesIO()
        gTTS(text=text, lang="th").write_to_fp(out)
        return out.getvalue()

    async def synthesize(self, text: str) -> bytes | None:
        """MP3 bytes, or None if TTS is off/unavailable (the bot then replies with text only)."""
        text = speakable(text)
        if self.engine == "off" or not text:
            return None
        if self.engine == "edge":
            try:
                return await self._edge(text)
            except Exception as exc:
                log.warning("edge-tts failed (%s); trying gTTS", exc)
        try:
            return await asyncio.to_thread(self._gtts, text)
        except Exception as exc:
            log.warning("gTTS failed too: %s", exc)
            return None
