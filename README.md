# Crestron Touch Panels for Home Assistant

Unofficial local control of Crestron TSW and TSS touch panels, over **one SSH console session per
panel that stays open**. Seen working with a TSS-7, a TSS-10 and a TSW-760 on firmware 3.002.1061.

## Status

| | |
|---|---|
| Tested | 23 tests against a fake panel on a real SSH server, and a run inside Home Assistant 2026.12.3 |
| Seen on real panels | Key login, every value it reads, and a session held open |
| Commands proven by hand on a TSS-10 | Light bar, wake, standby, brightness, auto brightness, standby timeout and app reload |
| **Not proven on hardware yet** | The integration sending those commands itself, volume, key backlight and reboot |

## What it adds, per panel

- **Light bar** light: colour and brightness. It reads the real colour back, and restores it after the
  panel restarts.
- **Screen** light: on is awake, off is standby, brightness is the LCD. Turn **Auto brightness** off if
  you want your own level to stick.
- **Reload** button, and a **Reboot** button that is disabled at first.
- Auto brightness, standby timeout, volume, internal temperature and last started. Disabled at first:
  key backlight and ambient light.

Side buttons and proximity are not included. I found no working source for them on these panels.

## Why SSH

Crestron documents its web API for the [TSW-70 series](https://sdkcon78221.crestron.com/sdk/TSW-70-API/Content/Topics/Home.htm)
only, the light bar is not in it, and it needs the admin password. The console needs only an SSH key.

The console's `bye` always ends with exit status **252**. That means "goodbye", not "failed". This
integration judges each command by its reply.

## Install

You need an SSH key that already works for the panel's console, saved where Home Assistant can read it.

1. In the Marketplace (formerly HACS), add this repository as a custom repository of type Integration
   and download it. Or copy `custom_components/crestron_panel` into `/config/custom_components/`.
2. Restart Home Assistant.
3. Go to Settings > Devices & services > Add integration > **Crestron Touch Panel**, once per panel.
   Enter its address, the console user and the path of the key.
4. Check the fingerprint and confirm. After that, only a panel with that host key is trusted.

To remove it, delete the entries, then remove the download and restart.

## Tests

```bash
uv venv --python 3.14 .venv && uv pip install -p .venv pytest-homeassistant-custom-component asyncssh && .venv/bin/pytest
```
