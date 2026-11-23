"""Round-trip speech test: Thai text -> edge-tts voice -> Whisper -> text, then compare.

Not a substitute for real human voices (synthetic speech is clean), but a quick,
repeatable way to compare Whisper model sizes and catch regressions.

  python -m jarvis.speech_eval                    # WHISPER_MODEL from env
  python -m jarvis.speech_eval base small medium  # compare sizes
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

from .config import load_settings
from .fallback import plan
from .speech import SpeechToText, TextToSpeech, correct_transcript

PHRASES = [
    "ห้องร้อนไหม",
    "ตอนนี้ความชื้นเท่าไหร่",
    "เปิดไฟสีน้ำเงินกะพริบ",
    "ปิดไฟ",
    "ถ้าอุณหภูมิเกิน 30 องศา ให้เปิดไฟแดง",
    "ขอกราฟอุณหภูมิ 10 นาทีล่าสุด",
    "มีกฎอะไรตั้งไว้บ้าง",
    "บอร์ด 2 ออนไลน์อยู่ไหม",
]
VOICES = ["th-TH-PremwadeeNeural", "th-TH-NiwatNeural"]


def cer(ref: str, hyp: str) -> float:
    """Character error rate, ignoring spaces (Thai has no word spacing anyway)."""
    r, h = ref.replace(" ", ""), hyp.replace(" ", "")
    d = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hc in enumerate(h, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (rc != hc))
    return d[len(h)] / max(1, len(r))


async def amain() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("models", nargs="*")
    p.add_argument("--json")
    args = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    s = load_settings()

    audio: dict[tuple[str, str], bytes] = {}
    for voice in VOICES:
        tts = TextToSpeech("edge", voice)
        for phrase in PHRASES:
            audio[(voice, phrase)] = await tts._edge(phrase)
    print(f"synthesized {len(audio)} clips")

    results = []
    for model in args.models or [s.whisper_model]:
        stt = SpeechToText(model, s.whisper_device, s.whisper_compute_type, "th")
        t0 = time.perf_counter()
        await stt.warm_up()
        load_s = time.perf_counter() - t0
        rows, total_cer, intent_ok, total_t = [], 0.0, 0, 0.0
        raw_cer_sum, raw_ok = 0.0, 0
        for (voice, phrase), data in audio.items():
            t0 = time.perf_counter()
            raw = await stt.transcribe(data, correct=False)
            dt = time.perf_counter() - t0
            text = correct_transcript(raw)
            raw_same = plan(phrase) == plan(raw)
            raw_cer_sum += cer(phrase, raw)
            raw_ok += raw_same
            c = cer(phrase, text)
            # Same intent? Compare what the keyword planner would do with each text.
            same = plan(phrase) == plan(text)
            total_cer += c
            intent_ok += same
            total_t += dt
            rows.append({"voice": voice, "said": phrase, "heard_raw": raw, "heard": text, "cer": round(c, 3),
                         "same_intent": same, "seconds": round(dt, 2)})
            print(f"[{model}] {'OK ' if same else 'BAD'} cer={c:.2f} {dt:4.1f}s  {phrase} -> {text}")
        n = len(audio)
        results.append({"model": model, "load_seconds": round(load_s, 1), "avg_cer": round(total_cer / n, 3),
                        "raw_avg_cer": round(raw_cer_sum / n, 3), "raw_same_intent": f"{raw_ok}/{n}",
                        "same_intent": f"{intent_ok}/{n}", "avg_seconds": round(total_t / n, 2), "rows": rows})

    print("\n| model | CER raw -> corrected | same intent raw -> corrected | avg time/clip |\n|---|---|---|---|")
    for r in results:
        print(f"| {r['model']} | {r['raw_avg_cer']:.1%} -> {r['avg_cer']:.1%} | {r['raw_same_intent']} -> {r['same_intent']} | {r['avg_seconds']} s |")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(amain()))
