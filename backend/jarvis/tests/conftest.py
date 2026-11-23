import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jarvis.config import Settings  # noqa: E402
from jarvis.rules import RuleStore  # noqa: E402
from jarvis.tools import ToolContext  # noqa: E402


class FakeSensors:
    def __init__(self, temp=28.0, humidity=60.0, pressure=1010.0, stale=False):
        self.values = {"temp_c": temp, "humidity_pct": humidity, "pressure_hpa": pressure}
        self.stale = stale
        self.fail = False

    async def latest(self, node):
        if self.fail:
            from jarvis.sensors import SensorError
            raise SensorError("REST down")
        from jarvis.sensors import comfort_level, heat_index_c
        hi = heat_index_c(self.values["temp_c"], self.values["humidity_pct"])
        return {"node": node, "has_data": True, **self.values, "heat_index_c": hi,
                "comfort": comfort_level(hi), "timestamp_utc": "2026-11-22 00:00:00",
                "age_seconds": 999 if self.stale else 2, "stale": self.stale}

    async def nodes(self):
        return [await self.latest(1), await self.latest(2)]

    async def history(self, node, minutes=60, limit=300):
        pts = [{"timestamp": f"2026-11-22 00:{i:02d}:00", "temp": 27 + i * 0.1, "humidity": 60, "pressure": 1010}
               for i in range(30)]
        return {"item_id": node, "minutes": minutes, "count": 30, "points": pts,
                "stats": {"temp": {"min": 27, "max": 29.9, "avg": 28.45, "first": 27, "last": 29.9, "change": 2.9}}}

    async def health(self):
        return True


class FakeBoard:
    def __init__(self, online=True):
        self.online = online
        self.sent = []
        self.connected = True

    async def send(self, node, action, **fields):
        cmd = {"id": "t", "action": action, **fields}
        self.sent.append((node, cmd))
        if not self.online:
            return {"delivered": False, "ack": None, "command": cmd, "error": "บอร์ดไม่ตอบกลับ"}
        ack = {"id": "t", "node": node, "ok": True, **fields}
        return {"delivered": True, "ack": ack, "command": cmd, "error": None}

    async def set_led(self, node, color, mode="solid"):
        return await self.send(node, "led", color=color, mode=mode)

    async def ping(self, node):
        return await self.send(node, "ping")

    def start(self):
        pass

    def stop(self):
        pass


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    s.data_dir = str(tmp_path)
    s.default_node = 1
    return s


@pytest.fixture
def ctx(settings):
    return ToolContext(chat_id=42, settings=settings, sensors=FakeSensors(), board=FakeBoard(),
                       rules=RuleStore(settings.data_dir))
