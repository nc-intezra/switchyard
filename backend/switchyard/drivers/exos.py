"""Extreme EXOS / Switch Engine over SSH with Netmiko.

EXOS has no candidate configuration, so Switchyard can't ask the switch what
a change would do. The dry-run is a text comparison: it lists the commands in
the candidate that aren't already in the running config. Commands are sent
one by one and the config is saved only if none of them return an error.
"""

from typing import Any

from switchyard.drivers.base import (
    ApplyResult,
    Capabilities,
    DeviceDriver,
    DeviceTarget,
    DiffResult,
    DiffSource,
    DriverError,
    Platform,
)

ERROR_MARKERS = ("error:", "invalid input", "%% ", "incomplete command", "ambiguous command")

TEXT_DIFF_WARNING = (
    "EXOS can't preview changes, so this is a text comparison: commands not found in the "
    "running config. The switch hasn't validated them."
)


def candidate_lines(candidate: str) -> list[str]:
    lines = []
    for raw in candidate.splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


class ExosDriver(DeviceDriver):
    platform = Platform.extreme_exos
    capabilities = Capabilities(
        device_side_diff=False, commit_confirm=False, rollback=False, replace=False
    )

    def __init__(self, target: DeviceTarget, connect_handler: Any = None, timeout: int = 60):
        super().__init__(target)
        if connect_handler is None:
            from netmiko import ConnectHandler

            connect_handler = ConnectHandler
        self._connect_handler = connect_handler
        self._timeout = timeout
        self._conn = None

    def connect(self) -> None:
        try:
            self._conn = self._connect_handler(
                device_type="extreme_exos",
                host=self.target.host,
                port=self.target.port or 22,
                username=self.target.username,
                password=self.target.password,
                timeout=self._timeout,
            )
        except Exception as exc:
            raise DriverError(f"can't connect to {self.target.host}: {exc}") from exc

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.disconnect()
            finally:
                self._conn = None

    @property
    def conn(self):
        if self._conn is None:
            raise DriverError("not connected")
        return self._conn

    def get_running_config(self) -> str:
        try:
            return self.conn.send_command("show configuration", read_timeout=120)
        except Exception as exc:
            raise DriverError(f"can't read the running config: {exc}") from exc

    def _new_commands(self, candidate: str) -> list[str]:
        running = {line.strip() for line in self.get_running_config().splitlines()}
        return [line for line in candidate_lines(candidate) if line not in running]

    def diff(self, candidate: str, *, replace: bool = False) -> DiffResult:
        if replace:
            raise DriverError("EXOS doesn't support replacing the whole config; use merge")
        new = self._new_commands(candidate)
        return DiffResult(
            diff="\n".join(f"+ {line}" for line in new),
            source=DiffSource.text,
            has_changes=bool(new),
            warnings=[TEXT_DIFF_WARNING],
        )

    def apply(
        self, candidate: str, *, replace: bool = False, confirm_timeout: int | None = None
    ) -> ApplyResult:
        if replace:
            raise DriverError("EXOS doesn't support replacing the whole config; use merge")
        if confirm_timeout:
            raise DriverError("EXOS does not support commit-confirm")
        new = self._new_commands(candidate)
        if not new:
            return ApplyResult(diff="")
        outputs = []
        for command in new:
            out = self.conn.send_command_timing(command)
            outputs.append(f"{self.target.hostname}# {command}\n{out}".rstrip())
            if any(marker in out.lower() for marker in ERROR_MARKERS):
                raise DriverError(
                    f"the switch rejected {command!r}; config not saved. Output:\n"
                    + "\n".join(outputs)
                )
        outputs.append(self.conn.save_config())
        return ApplyResult(diff="\n".join(f"+ {line}" for line in new), output="\n".join(outputs))
