"""Talk to Jarvis from the terminal (no Telegram needed). Great for testing and for the lessons.

  python -m jarvis.cli "ห้องร้อนไหม"            # one question
  python -m jarvis.cli                         # interactive chat
  python -m jarvis.cli --voice question.ogg    # speech-to-text, then ask
  python -m jarvis.cli --say "สวัสดีครับ" -o hi.mp3   # text-to-speech only
  python -m jarvis.cli --rules                 # run the rule checker once
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .bot import Jarvis
from .config import load_settings
from .rules import RuleEngine

CLI_CHAT_ID = 0


def _print_result(result, out_dir: Path) -> None:
    for i, step in enumerate(result.trace, 1):
        res = json.dumps(step["result"], ensure_ascii=False, default=str)
        print(f"  [{i}] {step['name']}({step['arguments']}) -> {res[:240]}")
    if result.used_fallback:
        print(f"  (fallback: {result.fallback_reason})")
    for k, (png, caption) in enumerate(result.photos):
        path = out_dir / f"chart_{k}.png"
        path.write_bytes(png)
        print(f"  [image] {caption} -> {path}")
    print(f"Jarvis> {result.text}")
    print(f"  ({result.elapsed_s:.1f}s, {result.llm_calls} LLM calls)")


async def amain(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("question", nargs="*")
    p.add_argument("--voice", help="audio file to transcribe and ask")
    p.add_argument("--say", help="only synthesize this text to speech")
    p.add_argument("-o", "--out", default=".", help="where to save audio/images (default: .)")
    p.add_argument("--rules", action="store_true", help="evaluate automation rules once")
    args = p.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    out = Path(args.out)
    out_file = out if out.suffix else None          # "-o reply.mp3" names a file, "-o out" a folder
    out_dir = out.parent if out_file else out
    out_dir.mkdir(parents=True, exist_ok=True)
    j = Jarvis(load_settings())
    j.board.start()
    try:
        if args.say:
            audio = await j.tts.synthesize(args.say)
            if not audio:
                print("TTS unavailable")
                return 1
            path = out_file or out_dir / "jarvis_tts.mp3"
            path.write_bytes(audio)
            print(f"saved {len(audio)} bytes -> {path}")
            return 0
        if args.rules:
            async def notify(chat_id, text):
                print(f"[notify chat {chat_id}] {text}")
            for line in await RuleEngine(j.rules, j.sensors, j.board, notify).check_once():
                print(line)
            return 0
        if args.voice:
            text = await j.stt.transcribe(Path(args.voice).read_bytes())
            print(f"You (voice)> {text}")
            _print_result(await j.ask(CLI_CHAT_ID, text), out_dir)
            return 0
        if args.question:
            _print_result(await j.ask(CLI_CHAT_ID, " ".join(args.question)), out_dir)
            return 0
        print("Jarvis CLI – type a question (Ctrl+C to quit)")
        while True:
            try:
                text = input("You> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if text:
                _print_result(await j.ask(CLI_CHAT_ID, text), out_dir)
    finally:
        j.board.stop()


def main() -> None:
    raise SystemExit(asyncio.run(amain()))


if __name__ == "__main__":
    main()
