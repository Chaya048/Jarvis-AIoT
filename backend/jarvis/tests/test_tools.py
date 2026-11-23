import pytest

from jarvis.sensors import comfort_level, heat_index_c
from jarvis.tools import run_tool, tool_schemas


def test_schemas_are_valid_openai_functions():
    names = set()
    for s in tool_schemas():
        assert s["type"] == "function"
        fn = s["function"]
        assert fn["name"] and fn["description"]
        assert fn["parameters"]["type"] == "object"
        names.add(fn["name"])
    assert {"get_current_readings", "set_led", "create_rule", "plot_history"} <= names


def test_heat_index_bands():
    assert heat_index_c(25, 50) == 25  # below 27 -> air temp
    assert heat_index_c(32, 70) > 38    # hot & humid feels much hotter
    assert comfort_level(25) == "สบาย"
    assert comfort_level(45) == "อันตราย"


@pytest.mark.asyncio
async def test_readings_default_node(ctx):
    r = await run_tool(ctx, "get_current_readings", {})
    assert r["node"] == 1 and r["temp_c"] == 28.0 and "note" not in r


@pytest.mark.asyncio
async def test_stale_reading_has_warning(ctx):
    ctx.sensors.stale = True
    r = await run_tool(ctx, "get_current_readings", {"node": "2"})
    assert r["node"] == 2 and "ออฟไลน์" in r["note"]


@pytest.mark.asyncio
async def test_set_led_validates_and_sends(ctx):
    r = await run_tool(ctx, "set_led", {"color": "RED", "mode": "blink", "node": 3})
    assert r["delivered"] is True
    assert ctx.board.sent == [(3, {"id": "t", "action": "led", "color": "red", "mode": "blink"})]


@pytest.mark.asyncio
async def test_set_led_rejects_bad_color_without_sending(ctx):
    r = await run_tool(ctx, "set_led", {"color": "rainbow"})
    assert "error" in r and ctx.board.sent == []


@pytest.mark.asyncio
async def test_unknown_tool_and_extra_args(ctx):
    assert "error" in await run_tool(ctx, "format_disk", {})
    r = await run_tool(ctx, "get_current_readings", {"node": 1, "evil": "x"})
    assert r["node"] == 1


@pytest.mark.asyncio
async def test_board_offline_reported(ctx):
    ctx.board.online = False
    r = await run_tool(ctx, "set_led", {"color": "green"})
    assert r["delivered"] is False and r["error"]


@pytest.mark.asyncio
async def test_rule_crud(ctx):
    r = await run_tool(ctx, "create_rule", {"metric": "temp", "operator": ">", "threshold": "30",
                                            "led_color": "red"})
    assert r["ok"] and r["rule"]["action"] == "led"
    lst = await run_tool(ctx, "list_rules", {})
    assert lst["count"] == 1
    rid = lst["rules"][0]["rule_id"]
    assert (await run_tool(ctx, "delete_rule", {"rule_id": rid}))["ok"]
    assert (await run_tool(ctx, "list_rules", {}))["count"] == 0


@pytest.mark.asyncio
async def test_rule_limit(ctx):
    ctx.settings.max_rules_per_chat = 1
    await run_tool(ctx, "create_rule", {"metric": "temp", "operator": ">", "threshold": 30})
    r = await run_tool(ctx, "create_rule", {"metric": "temp", "operator": ">", "threshold": 31})
    assert r["ok"] is False


@pytest.mark.asyncio
async def test_plot_attaches_png(ctx):
    r = await run_tool(ctx, "plot_history", {"metric": "temp", "minutes": 30})
    assert r["ok"]
    png, caption = ctx.photos[0]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
