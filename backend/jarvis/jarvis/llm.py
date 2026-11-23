"""Minimal chat client with tool calling for Ollama (native API) or any OpenAI-compatible server.

Internal message format (OpenAI style):
  {"role": "system"|"user"|"assistant", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "arguments": dict}]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field

import httpx

THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


class LLMError(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMReply:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)


def _parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            val = json.loads(raw)
            return val if isinstance(val, dict) else {}
        except ValueError:
            return {}
    return {}


def _calls_from_text(content: str, known: set[str]) -> list[ToolCall]:
    """Small models sometimes print the tool call as JSON text instead of using the API field."""
    text = content.strip()
    m = re.search(r"<tool_call>(.*?)</tool_call>", text, re.DOTALL)
    if m:
        text = m.group(1).strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    if not text.startswith("{"):
        return []
    try:
        obj = json.loads(text)
    except ValueError:
        return []
    if isinstance(obj, dict) and obj.get("name") in known:
        return [ToolCall(uuid.uuid4().hex[:8], obj["name"], _parse_args(obj.get("arguments") or obj.get("parameters")))]
    return []


class LLMClient:
    def __init__(self, api: str, base_url: str, model: str, api_key: str = "",
                 timeout: float = 90.0, temperature: float = 0.2, num_ctx: int = 4096):
        self.api = api
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature
        self.num_ctx = num_ctx

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        # ngrok free tunnels show an HTML warning page unless this header is present
        h["ngrok-skip-browser-warning"] = "1"
        return h

    # -- message conversion ----------------------------------------------
    @staticmethod
    def _to_ollama(messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append({"role": "assistant", "content": m.get("content", ""),
                            "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}}
                                           for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m.get("name", "")})
            else:
                out.append({"role": m["role"], "content": m.get("content", "")})
        return out

    @staticmethod
    def _to_openai(messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append({"role": "assistant", "content": m.get("content") or None,
                            "tool_calls": [{"id": c["id"], "type": "function",
                                            "function": {"name": c["name"],
                                                         "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}
                                           for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            else:
                out.append({"role": m["role"], "content": m.get("content", "")})
        return out

    # -- calls --------------------------------------------------------------
    async def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMReply:
        known = {t["function"]["name"] for t in tools or []}
        if "qwen3" in self.model.lower() and messages and messages[0]["role"] == "system":
            # Qwen3 "soft switch": skip the long hidden reasoning, which is far too slow for a voice bot.
            messages = [{**messages[0], "content": messages[0]["content"] + "\n/no_think"}, *messages[1:]]
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                if self.api == "openai":
                    body = {"model": self.model, "messages": self._to_openai(messages),
                            "temperature": self.temperature}
                    if tools:
                        body["tools"] = tools
                    resp = await client.post(f"{self.base_url}/v1/chat/completions", json=body,
                                             headers=self._headers())
                else:
                    body = {"model": self.model, "messages": self._to_ollama(messages), "stream": False,
                            "think": False, "keep_alive": "30m",
                            "options": {"temperature": self.temperature, "num_ctx": self.num_ctx}}
                    if tools:
                        body["tools"] = tools
                    resp = await client.post(f"{self.base_url}/api/chat", json=body, headers=self._headers())
                    if resp.status_code == 400 and "think" in resp.text:
                        body.pop("think")  # model without thinking support on some Ollama versions
                        resp = await client.post(f"{self.base_url}/api/chat", json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            raise LLMError(f"ติดต่อ LLM ที่ {self.base_url} ไม่ได้: {exc.__class__.__name__}") from exc
        if resp.status_code != 200:
            raise LLMError(f"LLM ตอบ HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise LLMError("LLM ส่งข้อมูลที่ไม่ใช่ JSON (URL ของ tunnel ถูกต้องไหม?)") from exc

        if self.api == "openai":
            msg = (data.get("choices") or [{}])[0].get("message", {})
            raw_calls = [(c.get("id") or uuid.uuid4().hex[:8], c.get("function", {})) for c in msg.get("tool_calls") or []]
        else:
            msg = data.get("message", {})
            raw_calls = [(uuid.uuid4().hex[:8], c.get("function", {})) for c in msg.get("tool_calls") or []]
        content = THINK_RE.sub("", msg.get("content") or "")
        if "</think>" in content:  # reasoning leaked without an opening tag
            content = content.rsplit("</think>", 1)[1]
        content = content.strip()
        calls = [ToolCall(cid, fn.get("name", ""), _parse_args(fn.get("arguments"))) for cid, fn in raw_calls]
        if not calls and known:
            calls = _calls_from_text(content, known)
            if calls:
                content = ""
        return LLMReply(content=content, tool_calls=calls)

    async def health(self) -> tuple[bool, str]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                if self.api == "openai":
                    r = await client.get(f"{self.base_url}/v1/models", headers=self._headers())
                    return r.status_code == 200, f"HTTP {r.status_code}"
                r = await client.get(f"{self.base_url}/api/tags", headers=self._headers())
                if r.status_code != 200:
                    return False, f"HTTP {r.status_code}"
                names = [m.get("name") for m in r.json().get("models", [])]
                if self.model not in names and f"{self.model}:latest" not in names:
                    return False, f"ไม่พบโมเดล {self.model} (มี: {', '.join(names) or '-'}) ให้รัน: ollama pull {self.model}"
                return True, "ok"
        except (httpx.HTTPError, ValueError) as exc:
            return False, exc.__class__.__name__
