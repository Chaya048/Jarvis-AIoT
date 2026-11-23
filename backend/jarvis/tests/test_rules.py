import pytest

from jarvis.rules import RuleEngine, RuleStore, evaluate


def test_edge_trigger_and_hysteresis(tmp_path):
    store = RuleStore(str(tmp_path))
    rule = store.add(1, 1, "temp", ">", 30, "notify", None)
    assert evaluate(rule, 29.0) is None
    assert evaluate(rule, 30.5) is True
    rule.triggered = True
    assert evaluate(rule, 31.0) is None      # still hot: no repeat
    assert evaluate(rule, 29.9) is None      # inside hysteresis band: stay triggered
    assert evaluate(rule, 29.5) is False     # clearly back: re-arm


@pytest.mark.asyncio
async def test_engine_fires_once_and_recovers(tmp_path):
    from conftest import FakeBoard, FakeSensors

    store = RuleStore(str(tmp_path))
    store.add(7, 1, "temp", ">", 30, "led", "red")
    sensors, board, sent = FakeSensors(temp=31), FakeBoard(), []

    async def notify(chat_id, text):
        sent.append((chat_id, text))

    engine = RuleEngine(store, sensors, board, notify)
    await engine.check_once()
    await engine.check_once()
    assert len(sent) == 1 and sent[0][0] == 7 and "ทำงาน" in sent[0][1]
    assert board.sent[-1][1]["color"] == "red"

    sensors.values["temp_c"] = 28
    await engine.check_once()
    assert len(sent) == 2 and "ปกติ" in sent[1][1]
    assert board.sent[-1][1]["color"] == "off"


@pytest.mark.asyncio
async def test_engine_ignores_stale_and_errors(tmp_path):
    from conftest import FakeBoard, FakeSensors

    store = RuleStore(str(tmp_path))
    store.add(7, 1, "temp", ">", 30, "notify", None)
    sensors, sent = FakeSensors(temp=35, stale=True), []

    async def notify(chat_id, text):
        sent.append(text)

    engine = RuleEngine(store, sensors, FakeBoard(), notify)
    await engine.check_once()
    sensors.fail = True
    await engine.check_once()
    assert sent == []
