"""Runtime settings for Jarvis, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = _env(name, "1" if default else "0").lower()
    return raw in ("1", "true", "yes", "on")


def _id_set(name: str) -> set[int]:
    ids = set()
    for part in _env(name).replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            ids.add(int(part))
    return ids


@dataclass
class Settings:
    # Telegram
    telegram_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))
    allowed_chat_ids: set[int] = field(default_factory=lambda: _id_set("ALLOWED_CHAT_IDS"))

    # IoT backend
    rest_api_url: str = field(default_factory=lambda: _env("REST_API_URL", "http://localhost:5000").rstrip("/"))
    mqtt_host: str = field(default_factory=lambda: _env("MQTT_BROKER", "localhost"))
    mqtt_port: int = field(default_factory=lambda: _int("MQTT_PORT", 1883))
    cmd_topic_prefix: str = field(default_factory=lambda: _env("CMD_TOPIC_PREFIX", "/cn466/cmd"))
    ack_topic_prefix: str = field(default_factory=lambda: _env("ACK_TOPIC_PREFIX", "/cn466/ack"))
    ack_timeout_s: float = field(default_factory=lambda: _float("ACK_TIMEOUT_S", 3.0))
    default_node: int = field(default_factory=lambda: _int("DEFAULT_NODE", 1))
    stale_after_s: int = field(default_factory=lambda: _int("STALE_AFTER_S", 120))

    # LLM ("ollama" native API or any "openai"-compatible endpoint)
    llm_api: str = field(default_factory=lambda: _env("LLM_API", "ollama").lower())
    llm_url: str = field(default_factory=lambda: _env("LLM_URL", "http://localhost:11434").rstrip("/"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "qwen3:4b"))
    llm_api_key: str = field(default_factory=lambda: _env("LLM_API_KEY"))
    llm_timeout_s: float = field(default_factory=lambda: _float("LLM_TIMEOUT_S", 90.0))
    llm_temperature: float = field(default_factory=lambda: _float("LLM_TEMPERATURE", 0.2))
    # Context window for Ollama. 4096 is plenty for this agent and keeps a 3-4B model inside a 4 GB GPU.
    llm_num_ctx: int = field(default_factory=lambda: _int("LLM_NUM_CTX", 4096))
    max_agent_steps: int = field(default_factory=lambda: _int("MAX_AGENT_STEPS", 5))
    history_turns: int = field(default_factory=lambda: _int("HISTORY_TURNS", 4))

    # Speech
    whisper_model: str = field(default_factory=lambda: _env("WHISPER_MODEL", "small"))
    whisper_device: str = field(default_factory=lambda: _env("WHISPER_DEVICE", "auto"))
    whisper_compute_type: str = field(default_factory=lambda: _env("WHISPER_COMPUTE_TYPE", "default"))
    whisper_language: str = field(default_factory=lambda: _env("WHISPER_LANGUAGE", "th"))
    tts_engine: str = field(default_factory=lambda: _env("TTS_ENGINE", "edge").lower())
    tts_voice: str = field(default_factory=lambda: _env("TTS_VOICE", "th-TH-PremwadeeNeural"))

    # Behaviour
    data_dir: str = field(default_factory=lambda: _env("JARVIS_DATA_DIR", "./jarvis_data"))
    rule_check_interval_s: int = field(default_factory=lambda: _int("RULE_CHECK_INTERVAL_S", 10))
    max_rules_per_chat: int = field(default_factory=lambda: _int("MAX_RULES_PER_CHAT", 10))
    trace_default: bool = field(default_factory=lambda: _bool("TRACE_DEFAULT", True))
    voice_reply_default: bool = field(default_factory=lambda: _bool("VOICE_REPLY_DEFAULT", False))
    # Speech recognition can turn "ปิดไฟ" into "เปิดไฟ": ask before acting on voice commands.
    confirm_voice_actions: bool = field(default_factory=lambda: _bool("CONFIRM_VOICE_ACTIONS", True))
    confirm_timeout_s: int = field(default_factory=lambda: _int("CONFIRM_TIMEOUT_S", 120))
    timezone: str = field(default_factory=lambda: _env("TZ", "Asia/Bangkok") or "Asia/Bangkok")


def load_settings() -> Settings:
    return Settings()
