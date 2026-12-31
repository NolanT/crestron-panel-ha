import asyncio

import asyncssh
import pytest

from custom_components.crestron_panel import console as con

from .conftest import host_key, make_console


async def test_one_session_for_everything(fake, panel):
    await panel.identify()
    await panel.update()
    await panel.update()
    await asyncio.gather(panel.set_led((1, 2, 3)), panel.set_volume(10), panel.set_brightness(50))
    assert fake.sessions == 1 and fake.led == (1, 2, 3)
    assert (panel.model, panel.firmware, panel.mac) == ("TSW-760", "3.002.1061", "00107f000001")


async def test_252_is_a_clean_goodbye(fake, panel, caplog):
    await panel.update()
    assert await panel.console.close() == con.CLEAN_EXIT
    assert fake.commands[-1] == "bye" and "unexpected" not in caplog.text


async def test_reads(fake, panel):
    s = await panel.update()
    assert (s.awake, s.brightness, s.auto_brightness, s.standby_timeout) == (True, 100, True, 5)
    assert (s.volume, s.key_backlight, s.temperature, s.led) == (75, 80, 72, (0, 0, 0))
    assert s.started.isoformat() == "2026-12-28T05:00:21"
    # Reading must never include the bare command that sends a panel to sleep.
    assert "standby" not in fake.commands and not [c for c in fake.commands if c.startswith("set")]


async def test_start_time_wobble_is_not_a_restart(fake, panel):
    """A real TSS-10 said 16:20:31, then 16:20:30, without restarting."""
    fake.started = "Monday, September 14, 2026 at 16:20:31"
    first = (await panel.update()).started
    fake.started = "Monday, September 14, 2026 at 16:20:30"
    assert (await panel.update()).started == first
    fake.started = "Tuesday, September 15, 2026 at 05:00:00"
    assert (await panel.update()).started.day == 15


async def test_led_matches_the_old_script(fake, panel):
    await panel.set_led((0, 100, 0))
    assert fake.commands == [
        "setdigitaljoin 30025 1",
        "setdigitaljoin 30026 1",
        "setdigitaljoin 30027 1",
        "setanalogjoin 33354 0",
        "setanalogjoin 33355 100",
        "setanalogjoin 33356 0",
    ]


async def test_idle_logout_is_invisible(fake, panel):
    await panel.update()
    fake.end_sessions(252)
    await asyncio.sleep(0.05)
    await panel.set_led((5, 0, 0))
    assert fake.led == (5, 0, 0) and fake.sessions == 2


async def test_session_ending_mid_command_is_retried(fake, panel):
    await panel.update()
    fake.end_on = "setanalogjoin 33355 100"
    await panel.set_led((0, 100, 0))
    assert fake.led == (0, 100, 0) and fake.sessions == 2


async def test_restart_is_never_repeated(fake, panel):
    await panel.update()
    fake.end_on = "apprestart"
    with pytest.raises(con.PanelConnectionError):
        await panel.reload()
    assert fake.commands.count("apprestart") == 1


async def test_no_answer_times_out_then_recovers(fake, panel):
    await panel.update()
    fake.silent = True
    with pytest.raises(con.PanelConnectionError):
        await panel.set_volume(1)
    fake.silent = False
    await panel.set_volume(2)
    assert fake.volume == 2


async def test_unknown_command_is_asked_once(fake, panel):
    fake.reject = {"temperature"}
    assert (await panel.update()).temperature is None
    await panel.update()
    assert fake.commands.count("temperature") == 1


async def test_rejected_write_raises(fake, panel):
    fake.reject = {"mastervol 5"}
    with pytest.raises(con.PanelCommandError):
        await panel.set_volume(5)


async def test_wrong_key_wrong_host_and_off(fake):
    other = asyncssh.generate_private_key("ecdsa-sha2-nistp256")
    c = make_console(fake, key=other)
    with pytest.raises(con.PanelAuthError):
        await c.run("ver")
    c = make_console(fake, host_key=other.export_public_key("openssh").decode())
    with pytest.raises(con.PanelHostKeyError):
        await c.run("ver")
    assert fake.commands == []
    await fake.stop()
    with pytest.raises(con.PanelConnectionError):
        await make_console(fake).run("ver")


async def test_host_key_fetch(fake):
    key = await con.fetch_host_key("127.0.0.1", fake.port)
    assert key.split()[:2] == host_key(fake).split()[:2]
    assert con.fingerprint(key).startswith("SHA256:")


async def test_input_checks(panel):
    with pytest.raises(ValueError):
        await panel.console.run("ver\nreboot")
    for call in (panel.set_volume(101), panel.set_standby_timeout(121), panel.set_led((0, 0, 200))):
        with pytest.raises(ValueError):
            await call
