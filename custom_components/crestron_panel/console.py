"""One held-open SSH console session to a Crestron touch panel.

No Home Assistant imports. Checked read-only against TSS-7, TSS-10 and TSW-760
panels on firmware 3.002.1061:

* The console prints "NAME>" when it is ready, then "\\r\\n<reply>\\r\\n\\r\\nNAME>".
* Echo is off, and no terminal (PTY) is needed.
* "bye" always ends the session with SSH exit status 252. That is the console's
  normal goodbye, not an error, so exit codes are never used to judge a command.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re

import asyncssh

_LOGGER = logging.getLogger(__name__)

CLEAN_EXIT = 252
HOST_KEY_ALGS = ["ecdsa-sha2-nistp256"]
_PROMPT = re.compile(r"(?:^|[\r\n])([A-Za-z0-9][A-Za-z0-9_\-]*)>\s*$")
# A panel answers an unknown word with "ERROR: Bad or Incomplete Command".
_REJECTED = re.compile(r"^\s*ERROR\b|bad or incomplete command", re.I)


class PanelError(Exception):
    """Base error."""


class PanelConnectionError(PanelError):
    """The panel is off, unreachable, or dropped the session."""


class PanelAuthError(PanelError):
    """The panel refused the SSH key, or the key file is unusable."""


class PanelHostKeyError(PanelError):
    """The panel's identity is not the one saved during set-up."""


class PanelCommandError(PanelError):
    """The console did not accept a command."""


async def fetch_host_key(host: str, port: int = 22, timeout: float = 10) -> str:
    """Return the panel's public host key, without logging in."""
    try:
        async with asyncio.timeout(timeout):
            key = await asyncssh.get_server_host_key(host, port, server_host_key_algs=HOST_KEY_ALGS)
    except (OSError, TimeoutError, asyncssh.Error) as err:
        raise PanelConnectionError(f"Cannot reach {host}: {err or 'timed out'}") from err
    if key is None:
        raise PanelConnectionError(f"{host} sent no host key")
    return key.export_public_key("openssh").decode().strip()


def fingerprint(host_key: str) -> str:
    return asyncssh.import_public_key(host_key).get_fingerprint()


class Console:
    """Serialises commands over one session, and reopens it when needed."""

    def __init__(
        self,
        host: str,
        username: str,
        client_key: asyncssh.SSHKey,
        host_key: str,
        *,
        port: int = 22,
        connect_timeout: float = 10,
        command_timeout: float = 8,
    ) -> None:
        self.host = host
        self.name: str | None = None
        self.sessions = 0
        self.last_exit: int | None = None
        self._port = port
        self._username = username
        self._client_key = client_key
        self._host_key = asyncssh.import_public_key(host_key)
        self._connect_timeout = connect_timeout
        self._command_timeout = command_timeout
        self._lock = asyncio.Lock()
        self._conn: asyncssh.SSHClientConnection | None = None
        self._proc: asyncssh.SSHClientProcess[str] | None = None

    @property
    def connected(self) -> bool:
        return self._proc is not None and not self._proc.is_closing()

    async def _open(self) -> None:
        if self.connected:
            return
        await self._drop()
        try:
            async with asyncio.timeout(self._connect_timeout):
                self._conn = await asyncssh.connect(
                    self.host,
                    self._port,
                    username=self._username,
                    client_keys=[self._client_key],
                    known_hosts=([self._host_key], [], []),
                    server_host_key_algs=HOST_KEY_ALGS,
                    preferred_auth="publickey",
                    agent_path=None,
                    config=None,
                    keepalive_interval=20,
                    keepalive_count_max=3,
                )
                self._proc = await self._conn.create_process(encoding="utf-8", errors="replace")
                await self._read_to_prompt()
        except asyncssh.HostKeyNotVerifiable as err:
            await self._drop()
            raise PanelHostKeyError(f"{self.host} has a different host key") from err
        except asyncssh.PermissionDenied as err:
            await self._drop()
            raise PanelAuthError(f"{self.host} refused the SSH key") from err
        except (OSError, TimeoutError, asyncssh.Error) as err:
            await self._drop()
            raise PanelConnectionError(f"Cannot connect to {self.host}: {err or 'timed out'}") from err
        except PanelConnectionError:
            await self._drop()
            raise
        self.sessions += 1

    async def _read_to_prompt(self) -> str:
        assert self._proc is not None
        text = ""
        while not (match := _PROMPT.search(text)):
            chunk = await self._proc.stdout.read(4096)
            if not chunk:
                raise PanelConnectionError(f"{self.host} closed the console session")
            text += chunk
        self.name = match[1]
        return text[: match.start()].replace("\r", "").strip()

    async def _drop(self) -> None:
        proc, self._proc = self._proc, None
        conn, self._conn = self._conn, None
        if proc is not None:
            self.last_exit = proc.exit_status
            proc.close()
        if conn is not None:
            conn.close()
            with contextlib.suppress(OSError, TimeoutError, asyncssh.Error):
                async with asyncio.timeout(2):
                    await conn.wait_closed()

    async def _exchange(self, command: str) -> str:
        assert self._proc is not None
        try:
            async with asyncio.timeout(self._command_timeout):
                self._proc.stdin.write(command + "\n")
                await self._proc.stdin.drain()
                reply = await self._read_to_prompt()
        except (OSError, TimeoutError, asyncssh.Error) as err:
            await self._drop()
            raise PanelConnectionError(f"{self.host} did not answer: {err or 'timed out'}") from err
        except PanelConnectionError:
            await self._drop()
            raise
        if _REJECTED.search(reply):
            raise PanelCommandError(f"{command!r}: {reply.splitlines()[0]}")
        return reply

    async def run(self, *commands: str, repeatable: bool = True) -> list[str]:
        """Run commands in order and return their replies.

        An idle session may have been ended by the panel (it logs out idle
        consoles, with exit status 252). Repeatable commands are then sent
        again on a new session. Commands such as a restart are sent once.
        """
        for command in commands:
            if not command.isprintable():
                raise ValueError("Commands must be a single printable line")
        async with self._lock:
            reused = self.connected
            await self._open()
            try:
                return [await self._exchange(c) for c in commands]
            except PanelConnectionError:
                if not (reused and repeatable):
                    raise
                _LOGGER.debug("%s: session ended (exit %s), reopening", self.host, self.last_exit)
                await self._open()
                return [await self._exchange(c) for c in commands]

    async def close(self) -> int | None:
        """Say goodbye. 252 is the expected exit status."""
        async with self._lock:
            if self.connected and self._proc is not None:
                proc = self._proc
                with contextlib.suppress(OSError, TimeoutError, asyncssh.Error):
                    async with asyncio.timeout(3):
                        proc.stdin.write("bye\n")
                        await proc.wait_closed()
                if proc.exit_status not in (None, 0, CLEAN_EXIT):
                    _LOGGER.debug("%s: unexpected exit status %s", self.host, proc.exit_status)
            await self._drop()
            return self.last_exit
