"""What the console commands mean. No Home Assistant imports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import re

from .console import Console, PanelCommandError

# Reserved joins that control the light bar.
LED_ENABLE = (30025, 30026, 30027)
LED_LEVEL = (33354, 33355, 33356)
AMBIENT_JOIN = 17219
START_JITTER = timedelta(seconds=30)

type Rgb = tuple[int, int, int]


@dataclass
class PanelState:
    awake: bool | None = None
    brightness: int | None = None
    auto_brightness: bool | None = None
    standby_timeout: int | None = None
    volume: int | None = None
    key_backlight: int | None = None
    temperature: int | None = None
    ambient: int | None = None
    started: datetime | None = None
    led: Rgb | None = None  # each channel 0-100


def _number(pattern: str, text: str) -> int | None:
    match = re.search(pattern, text, re.I)
    return int(match[1]) if match else None


def _percent(value: int, what: str) -> int:
    if not 0 <= value <= 100:
        raise ValueError(f"{what} must be 0-100")
    return value


class Panel:
    """Typed operations on one panel."""

    def __init__(self, console: Console) -> None:
        self.console = console
        self.state = PanelState()
        self.model: str | None = None
        self.firmware: str | None = None
        self.mac: str | None = None
        self._unsupported: set[str] = set()

    async def _ask(self, command: str) -> str:
        if command in self._unsupported:
            return ""
        try:
            return (await self.console.run(command))[0]
        except PanelCommandError:
            self._unsupported.add(command)
            return ""

    async def identify(self) -> None:
        """Parse e.g. "TSW-760 [v3.002.1061 (Tue Jun  4 ...), #86B23666] @E-00107f000000"."""
        text = await self._ask("ver")
        if match := re.search(r"@E-([0-9a-f]{12})", text, re.I):
            self.mac = match[1].lower()
        if match := re.search(r"^\s*([\w\-]+)\s.*?\[?v?(\d+\.\d+\.\d+)", text, re.M):
            self.model, self.firmware = match[1], match[2]
        else:
            self.model = self.console.name

    async def update(self) -> PanelState:
        s = self.state
        power = await self._ask("powerstate")
        if match := re.search(r"Current Power (?:State|Source)\s*:\s*(.+)", power, re.I):
            s.awake = "standby" not in match[1].lower()
        s.brightness = _number(r"brightness level:\s*(\d+)", await self._ask("brightness"))
        auto = re.search(r"LCD Auto-brightness:\s*(ON|OFF)", await self._ask("autobrightness"), re.I)
        s.auto_brightness = auto[1].upper() == "ON" if auto else None
        s.standby_timeout = _number(r"standby timeout:\s*(\d+)", await self._ask("stbyto"))
        s.volume = _number(r"volume level:\s*(\d+)", await self._ask("mastervol"))
        s.key_backlight = _number(r"hardkey brightness level:\s*(\d+)", await self._ask("keybkl"))
        s.temperature = _number(r"Temperature:\s*(\d+)\s*C", await self._ask("temperature"))
        s.ambient = _number(r"ANALOG=(\d+)", await self._ask(f"getanalogjoin {AMBIENT_JOIN}"))
        if match := re.search(r"last started on:\s*\w+, (.+)", await self._ask("uptime")):
            try:
                started = datetime.strptime(match[1].strip(), "%B %d, %Y at %H:%M:%S")
                # The panel works this out from its uptime, so it wobbles by a second.
                if s.started is None or abs(started - s.started) > START_JITTER:
                    s.started = started
            except ValueError:
                s.started = None
        s.led = await self._read_led()
        return s

    async def _read_led(self) -> Rgb | None:
        levels = []
        for enable, level in zip(LED_ENABLE, LED_LEVEL, strict=True):
            on = _number(r"DIGITAL=(\d+)", await self._ask(f"getdigitaljoin {enable}"))
            value = _number(r"ANALOG=(\d+)", await self._ask(f"getanalogjoin {level}"))
            if on is None or value is None:
                return None
            levels.append(min(value, 100) if on else 0)
        return (levels[0], levels[1], levels[2])

    async def set_led(self, rgb: Rgb) -> None:
        """Enable the three channels, then set their levels."""
        for value in rgb:
            _percent(value, "colour level")
        await self.console.run(
            *(f"setdigitaljoin {join} 1" for join in LED_ENABLE),
            *(f"setanalogjoin {j} {v}" for j, v in zip(LED_LEVEL, rgb, strict=True)),
        )
        self.state.led = rgb

    async def set_awake(self, awake: bool) -> None:
        # Bare "standby" puts the panel to sleep.
        await self.console.run("standby off" if awake else "standby")
        self.state.awake = awake

    async def set_brightness(self, percent: int) -> None:
        await self.console.run(f"brightness {_percent(percent, 'brightness')}")
        self.state.brightness = percent

    async def set_auto_brightness(self, on: bool) -> None:
        await self.console.run(f"autobrightness {'lcdon' if on else 'lcdoff'}")
        self.state.auto_brightness = on

    async def set_standby_timeout(self, minutes: int) -> None:
        if not 0 <= minutes <= 120:
            raise ValueError("standby timeout must be 0-120")
        await self.console.run(f"stbyto {minutes}")
        self.state.standby_timeout = minutes

    async def set_volume(self, percent: int) -> None:
        await self.console.run(f"mastervol {_percent(percent, 'volume')}")
        self.state.volume = percent

    async def set_key_backlight(self, percent: int) -> None:
        await self.console.run(f"keybkl {_percent(percent, 'key backlight')}")
        self.state.key_backlight = percent

    async def reload(self) -> None:
        """Restart the panel's app, which reloads the dashboard."""
        await self.console.run("apprestart", repeatable=False)

    async def reboot(self) -> None:
        await self.console.run("reboot", repeatable=False)
