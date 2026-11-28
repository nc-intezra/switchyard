"""The interface every device platform implements.

The change service, dry-run and GUI only talk to this interface, so they never
need to know which vendor they are dealing with. Implementations arrive in
step 3 (see docs/design.md, section 5).
"""

from __future__ import annotations

import abc
import enum
from dataclasses import dataclass, field


class Platform(enum.StrEnum):
    cisco_ios = "cisco_ios"
    cisco_nxos = "cisco_nxos"
    juniper_junos = "juniper_junos"
    extreme_exos = "extreme_exos"
    netgate_tnsr = "netgate_tnsr"
    unifi_os = "unifi_os"


class DiffSource(enum.StrEnum):
    # The device computed the diff and validated the candidate (e.g. Junos commit check).
    device = "device"
    # Switchyard compared texts; the device has not validated the candidate.
    text = "text"


@dataclass(frozen=True)
class Capabilities:
    # The device computes the diff and validates the candidate.
    device_side_diff: bool
    # apply(confirm_timeout=...) reverts on the device unless confirm() is called.
    commit_confirm: bool
    # rollback(previous_config) can restore the pre-change config.
    rollback: bool
    # apply(replace=True) is supported.
    replace: bool = True


@dataclass
class DiffResult:
    diff: str
    source: DiffSource
    has_changes: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class ApplyResult:
    # The diff that was actually committed.
    diff: str
    # True while a commit-confirm timer is running and confirm() is still needed.
    pending_confirm: bool = False
    output: str = ""


@dataclass
class DeviceTarget:
    hostname: str
    host: str
    platform: Platform
    port: int | None = None
    username: str | None = None
    password: str | None = None
    enable_secret: str | None = None
    extra: dict[str, str] = field(default_factory=dict)

    def __repr__(self) -> str:  # never print secrets
        return f"DeviceTarget({self.hostname!r}, {self.host!r}, {self.platform.value})"


class DriverError(Exception):
    pass


class DeviceDriver(abc.ABC):
    platform: Platform
    capabilities: Capabilities

    def __init__(self, target: DeviceTarget) -> None:
        self.target = target

    @abc.abstractmethod
    def connect(self) -> None: ...

    @abc.abstractmethod
    def close(self) -> None: ...

    @abc.abstractmethod
    def get_running_config(self) -> str: ...

    @abc.abstractmethod
    def diff(self, candidate: str, *, replace: bool = False) -> DiffResult:
        """Dry-run: what would change. Must not change the device."""

    @abc.abstractmethod
    def apply(
        self, candidate: str, *, replace: bool = False, confirm_timeout: int | None = None
    ) -> ApplyResult:
        """Apply the candidate. With confirm_timeout, revert unless confirm() is called."""

    def confirm(self) -> None:
        """Keep a change applied with confirm_timeout. Opens its own session if needed."""
        raise DriverError(f"{self.platform.value} does not support commit-confirm")

    def rollback(self, previous_config: str) -> ApplyResult:
        """Restore previous_config (the running config captured before apply)."""
        raise DriverError(f"{self.platform.value} has no automatic rollback")

    def __enter__(self) -> DeviceDriver:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
