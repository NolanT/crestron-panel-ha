import asyncio
from datetime import timedelta
import json

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.crestron_panel.diagnostics import async_get_config_entry_diagnostics

BAR, SCREEN = "light.utility_light_bar", "light.utility_screen"


async def call(hass, domain, service, **data):
    await hass.services.async_call(domain, service, data, blocking=True)
    await hass.async_block_till_done()


async def poll(hass):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_flow(hass, fake, key_file, local_port):
    data = {"name": "Utility", "host": "127.0.0.1", "username": "admin", "key_file": "/nope"}
    r = await hass.config_entries.flow.async_init("crestron_panel", context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    assert r["errors"] == {"base": "invalid_auth"}
    data["key_file"] = key_file
    r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    assert r["step_id"] == "confirm" and r["description_placeholders"]["fingerprint"].startswith("SHA256:")
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] == "create_entry" and "PRIVATE" not in json.dumps(dict(r["data"]))
    await hass.async_block_till_done()
    assert hass.states.get(SCREEN).state == "on"
    r = await hass.config_entries.flow.async_init("crestron_panel", context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    assert r["reason"] == "already_configured"
    await hass.config_entries.async_unload(hass.config_entries.async_entries("crestron_panel")[0].entry_id)


async def test_flow_unreachable(hass, fake, key_file, local_port):
    await fake.stop()
    r = await hass.config_entries.flow.async_init("crestron_panel", context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"name": "x", "host": "127.0.0.1", "username": "admin", "key_file": key_file}
    )
    assert r["errors"] == {"base": "cannot_connect"}


async def test_light_bar(hass, fake, entry):
    assert hass.states.get(BAR).state == "off"
    await call(hass, "light", "turn_on", entity_id=BAR, rgb_color=[0, 255, 0], brightness=255)
    assert fake.led == (0, 100, 0)
    await call(hass, "light", "turn_on", entity_id=BAR, rgb_color=[255, 100, 10], brightness=77)
    s = hass.states.get(BAR)
    assert fake.led == (30, 12, 1) and s.attributes["rgb_color"] == (255, 100, 10)
    await poll(hass)
    assert hass.states.get(BAR).attributes["brightness"] == 77
    await call(hass, "light", "turn_off", entity_id=BAR)
    assert fake.led == (0, 0, 0) and hass.states.get(BAR).state == "off"
    await call(hass, "light", "turn_on", entity_id=BAR)
    assert fake.led == (30, 12, 1)
    # Changed by something else.
    fake.analog.update({33354: 100, 33355: 0, 33356: 0})
    await poll(hass)
    assert hass.states.get(BAR).attributes["rgb_color"] == (255, 0, 0)
    assert fake.led == (100, 0, 0)


async def test_colour_returns_after_power_loss(hass, fake, entry):
    await call(hass, "light", "turn_on", entity_id=BAR, rgb_color=[255, 0, 0], brightness=255)
    port = fake.port
    await fake.stop()
    await poll(hass)
    assert hass.states.get(BAR).state == "unavailable"
    fake.boot("Tuesday, December 29, 2026 at 05:00:20")
    assert fake.led == (0, 0, 0)
    await fake.start(port)
    await poll(hass)
    assert fake.led == (100, 0, 0) and hass.states.get(BAR).state == "on"


async def test_colour_returns_if_ha_was_down_too(hass, fake, entry):
    await call(hass, "light", "turn_on", entity_id=BAR, rgb_color=[0, 0, 255], brightness=255)
    await hass.config_entries.async_unload(entry.entry_id)
    fake.boot("Tuesday, December 29, 2026 at 05:00:20")
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await poll(hass)
    assert fake.led == (0, 0, 100)


async def test_screen_and_settings(hass, fake, entry):
    await call(hass, "light", "turn_off", entity_id=SCREEN)
    assert not fake.awake and hass.states.get(SCREEN).state == "off"
    await call(hass, "light", "turn_on", entity_id=SCREEN, brightness=128)
    assert fake.awake and fake.brightness == 50
    await call(hass, "switch", "turn_off", entity_id="switch.utility_auto_brightness")
    assert fake.auto == "OFF"
    await call(hass, "number", "set_value", entity_id="number.utility_standby_timeout", value=0)
    await call(hass, "number", "set_value", entity_id="number.utility_volume", value=20)
    assert (fake.stbyto, fake.volume) == (0, 20)
    await call(hass, "button", "press", entity_id="button.utility_reload")
    assert fake.commands[-1] == "apprestart"
    assert hass.states.get("sensor.utility_internal_temperature").state == "72"
    reg = er.async_get(hass)
    assert reg.async_get("button.utility_reboot").disabled_by is not None


async def test_idle_logout_never_shows(hass, fake, entry):
    fake.end_sessions(252)
    await asyncio.sleep(0.05)
    await poll(hass)
    assert hass.states.get(SCREEN).state == "on"
    assert fake.sessions == 2 and fake.max_open == 1


async def test_changed_host_key_stops_and_asks(hass, fake, entry):
    import asyncssh

    port = fake.port
    await fake.stop()
    fake.host_key = asyncssh.generate_private_key("ecdsa-sha2-nistp256")
    await fake.start(port)
    fake.commands.clear()
    await poll(hass)
    assert hass.states.get(SCREEN).state == "unavailable" and fake.commands == []
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    data = {k: entry.data[k] for k in ("host", "username", "key_file")}
    r = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], data)
    assert r["step_id"] == "confirm"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert hass.states.get(SCREEN).state == "on"


async def test_retry_and_unload(hass, fake, entry):
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["connected"] and "127.0.0.1" not in str(diag)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert fake.commands[-1] == "bye"
    await fake.stop()
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
