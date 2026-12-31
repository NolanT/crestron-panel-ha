from functools import partial
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.crestron_panel import console as con
from custom_components.crestron_panel.panel import Panel

from .fake_panel import FakePanel


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations, socket_enabled):
    return


@pytest.fixture
async def fake():
    panel = FakePanel()
    await panel.start()
    yield panel
    await panel.stop()


def host_key(fake):
    return fake.host_key.export_public_key("openssh").decode().strip()


def make_console(fake, **kwargs):
    args = {"port": fake.port, "connect_timeout": 3, "command_timeout": 0.5} | kwargs
    return con.Console(
        "127.0.0.1", "admin", args.pop("key", fake.user_key), args.pop("host_key", host_key(fake)), **args
    )


@pytest.fixture
async def panel(fake):
    p = Panel(make_console(fake))
    yield p
    await p.console.close()


@pytest.fixture
def key_file(fake, tmp_path):
    path = tmp_path / "id"
    fake.user_key.write_private_key(path)
    return str(path)


@pytest.fixture
def local_port(fake):
    """Send the integration to the fake's port instead of 22."""
    with (
        patch(
            "custom_components.crestron_panel.coordinator.Console",
            partial(con.Console, port=fake.port, connect_timeout=3, command_timeout=0.5),
        ),
        patch(
            "custom_components.crestron_panel.config_flow.fetch_host_key",
            partial(con.fetch_host_key, port=fake.port),
        ),
    ):
        yield


@pytest.fixture
async def entry(hass, fake, key_file, local_port):
    e = MockConfigEntry(
        domain="crestron_panel",
        title="Utility",
        unique_id=fake.mac,
        data={"host": "127.0.0.1", "username": "admin", "key_file": key_file, "host_key": host_key(fake)},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    yield e
    if e.state.recoverable:
        await hass.config_entries.async_unload(e.entry_id)
