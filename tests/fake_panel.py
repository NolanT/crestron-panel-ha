"""A fake Crestron console on a real local SSH server.

Texts were copied from TSS-7, TSS-10 and TSW-760 consoles (firmware
3.002.1061). "bye" ends with status 252, as on the real panels.
"""

from __future__ import annotations

import asyncio
import re

import asyncssh


class FakePanel:
    def __init__(self) -> None:
        self.host_key = asyncssh.generate_private_key("ecdsa-sha2-nistp256")
        self.user_key = asyncssh.generate_private_key("ecdsa-sha2-nistp256")
        self.model = "TSW-760"
        self.awake_text = "Power State : Full Power"
        self.mac = "00107f000001"
        self.port = 0
        self.commands: list[str] = []
        self.sessions = 0
        self.open_sessions = 0
        self.max_open = 0
        self.reject: set[str] = set()
        self.silent = False
        self.end_on: str | None = None  # end the session when this arrives
        self._procs: set[asyncssh.SSHServerProcess] = set()
        self._conns: set[asyncssh.SSHServerConnection] = set()
        self._server: asyncssh.SSHAcceptor | None = None
        self.boot("Monday, December 28, 2026 at 05:00:21")

    def boot(self, started: str) -> None:
        self.started = started
        self.awake = True
        self.brightness, self.auto, self.stbyto, self.volume, self.keybkl = 100, "ON", 5, 75, 80
        self.digital = dict.fromkeys((30025, 30026, 30027), 0)
        self.analog = dict.fromkeys((33354, 33355, 33356, 17219), 0)

    @property
    def led(self) -> tuple[int, ...]:
        return tuple(self.analog[33354 + i] * self.digital[30025 + i] for i in range(3))

    async def start(self, port: int = 0) -> None:
        panel = self

        class Server(asyncssh.SSHServer):
            def connection_made(self, conn: asyncssh.SSHServerConnection) -> None:
                self.conn = conn
                panel._conns.add(conn)

            def connection_lost(self, exc: Exception | None) -> None:
                panel._conns.discard(self.conn)

            def begin_auth(self, username: str) -> bool:
                return True

            def public_key_auth_supported(self) -> bool:
                return True

            def validate_public_key(self, username: str, key: asyncssh.SSHKey) -> bool:
                return username == "admin" and key.public_data == panel.user_key.public_data

        self._server = await asyncssh.create_server(
            Server,
            "127.0.0.1",
            port,
            server_host_keys=[self.host_key],
            process_factory=self._session,
            encoding="utf-8",
        )
        self.port = self._server.get_port()

    async def stop(self) -> None:
        """Power loss: connections are cut without a goodbye."""
        for conn in list(self._conns):
            conn.abort()
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def end_sessions(self, status: int = 252) -> None:
        for proc in list(self._procs):
            proc.exit(status)

    async def _session(self, proc: asyncssh.SSHServerProcess) -> None:
        self.sessions += 1
        self.open_sessions += 1
        self.max_open = max(self.max_open, self.open_sessions)
        self._procs.add(proc)
        prompt = f"{self.model}>"
        proc.stdout.write(f"\r\n{self.model} Control Console\r\n\r\n{prompt}")
        try:
            while line := await proc.stdin.readline():
                command = line.strip()
                self.commands.append(command)
                if self.silent:
                    continue
                if command == "bye" or command == self.end_on:
                    self.end_on = None
                    proc.stdout.write("\r\nDisconnecting Bye....\r\n")
                    proc.exit(252)
                    return
                reply = self.answer(command)
                # Real output arrives in pieces.
                proc.stdout.write("\r\n" + reply.replace("\n", "\r\n"))
                await asyncio.sleep(0)
                proc.stdout.write(f"\r\n\r\n{prompt}")
        except asyncssh.Error, OSError:
            pass
        finally:
            self._procs.discard(proc)
            self.open_sessions -= 1

    def answer(self, c: str) -> str:
        if c in self.reject:
            return "ERROR: Bad or Incomplete Command"
        if c == "ver":
            return f"{self.model} [v3.002.1061 (Tue Jun  4 16:32:15 EDT 2024), #00000000] @E-{self.mac}"
        if c == "powerstate":
            return f"Current {self.awake_text if self.awake else 'Power Source : Standby'}"
        if c == "brightness":
            return f"Current LCD brightness level: {self.brightness}%"
        if c == "stbyto":
            return f"Current standby timeout: {self.stbyto}"
        if c == "mastervol":
            return f"Current master volume level: {self.volume}%"
        if c == "keybkl":
            return f"Current hardkey brightness level: {self.keybkl}%"
        if c == "temperature":
            return "Current CPU/SATA Temperature: 72C\nCurrent PMIC Junction Temperature: 71C"
        if c == "uptime":
            return f"The system has been running for 0 days\nThe system last started on: {self.started}"
        if c == "autobrightness":
            return (
                f"\tLCD Auto-brightness: {self.auto}\n\tCurrent LCD presets: LO - 10%, HI - 80%\n"
                "\tCurrent LCD Threshold: 50%\n\tKEYBKL Auto-brightness: OFF"
            )
        if c in ("standby", "standby off"):
            self.awake = c != "standby"
        elif m := re.fullmatch(r"(brightness|stbyto|keybkl) (\d+)", c):
            setattr(self, m[1], int(m[2]))
        elif m := re.fullmatch(r"mastervol (\d+)", c):
            self.volume = int(m[1])
        elif c in ("autobrightness lcdon", "autobrightness lcdoff"):
            self.auto = "ON" if c.endswith("on") else "OFF"
        elif m := re.fullmatch(r"get(digital|analog)join (\d+)", c):
            return f"{m[1].upper()}={getattr(self, m[1])[int(m[2])]}"
        elif m := re.fullmatch(r"set(digital|analog)join (\d+) (\d+)", c):
            getattr(self, m[1])[int(m[2])] = int(m[3])
        elif c not in ("apprestart", "reboot"):
            return "ERROR: Bad or Incomplete Command"
        return ""
