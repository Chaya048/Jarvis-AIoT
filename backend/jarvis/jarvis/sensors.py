"""Read sensor data from the collector's REST API and add derived values (heat index, comfort)."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import httpx


class SensorError(RuntimeError):
    """The REST API could not be reached or returned something unusable."""


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)


def parse_utc(ts: str | None) -> datetime | None:
    """SQLite CURRENT_TIMESTAMP ('YYYY-MM-DD HH:MM:SS', UTC) -> aware datetime."""
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def heat_index_c(temp_c: float | None, humidity: float | None) -> float | None:
    """Apparent temperature (NOAA Rothfusz regression), in °C.

    Below ~27 °C the heat index is basically the air temperature, so we return it as is.
    """
    if temp_c is None or humidity is None:
        return None
    if temp_c < 27.0:
        return round(temp_c, 1)
    t = temp_c * 9 / 5 + 32
    rh = humidity
    hi = (-42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
          - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
          + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh)
    if rh < 13 and 80 <= t <= 112:
        hi -= ((13 - rh) / 4) * math.sqrt((17 - abs(t - 95)) / 17)
    elif rh > 85 and 80 <= t <= 87:
        hi += ((rh - 85) / 10) * ((87 - t) / 5)
    return round((hi - 32) * 5 / 9, 1)


def comfort_level(heat_index: float | None) -> str | None:
    """Thai label using the usual heat-index bands (same bands as the Thai Department of Health)."""
    if heat_index is None:
        return None
    if heat_index < 27:
        return "สบาย"
    if heat_index < 33:
        return "เฝ้าระวัง (เริ่มร้อน)"
    if heat_index < 42:
        return "เตือนภัย (ร้อนมาก)"
    if heat_index < 52:
        return "อันตราย"
    return "อันตรายมาก"


class SensorAPI:
    def __init__(self, base_url: str, stale_after_s: int = 120, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.stale_after_s = stale_after_s
        self.timeout = timeout

    async def _get(self, path: str, params: dict | None = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise SensorError(f"REST API ไม่ตอบสนอง ({url}): {exc.__class__.__name__}") from exc
        if resp.status_code != 200:
            raise SensorError(f"REST API ตอบ HTTP {resp.status_code} ที่ {url}")
        try:
            return resp.json()
        except ValueError as exc:
            raise SensorError(f"REST API ส่ง JSON ไม่ถูกต้องที่ {url}") from exc

    def _enrich(self, node: int, raw: dict, now: datetime | None = None) -> dict:
        temp = _num(raw.get("temp"))
        hum = _num(raw.get("humidity"))
        press = _num(raw.get("pressure"))
        ts = parse_utc(raw.get("timestamp"))
        now = now or datetime.now(timezone.utc)
        age = int((now - ts).total_seconds()) if ts else None
        hi = heat_index_c(temp, hum)
        has_data = any(v is not None for v in (temp, hum, press))
        return {
            "node": node,
            "has_data": has_data,
            "temp_c": round(temp, 2) if temp is not None else None,
            "humidity_pct": round(hum, 2) if hum is not None else None,
            "pressure_hpa": round(press, 2) if press is not None else None,
            "heat_index_c": hi,
            "comfort": comfort_level(hi),
            "timestamp_utc": raw.get("timestamp"),
            "age_seconds": age,
            "stale": (age is None) or age > self.stale_after_s,
        }

    async def latest(self, node: int) -> dict:
        raw = await self._get(f"/items/{int(node)}")
        if not isinstance(raw, dict):
            raise SensorError("รูปแบบข้อมูลจาก /items ไม่ถูกต้อง")
        return self._enrich(int(node), raw)

    async def nodes(self) -> list[dict]:
        raw = await self._get("/nodes")
        items = raw.get("nodes", []) if isinstance(raw, dict) else raw
        out = []
        for item in items or []:
            try:
                node = int(item.get("node"))
            except (TypeError, ValueError):
                continue
            out.append(self._enrich(node, item))
        return out

    async def history(self, node: int, minutes: int = 60, limit: int = 300) -> dict:
        raw = await self._get(f"/history/{int(node)}", params={"minutes": int(minutes), "limit": int(limit)})
        if not isinstance(raw, dict):
            raise SensorError("รูปแบบข้อมูลจาก /history ไม่ถูกต้อง")
        return raw

    async def health(self) -> bool:
        try:
            await self._get("/")
            return True
        except SensorError:
            return False
