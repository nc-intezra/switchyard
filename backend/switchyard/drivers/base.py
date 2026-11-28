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
    device_side_diff: bool
    commit_confirm: bool
    native_rollback: bool


@dataclass
class DiffResult:
    diff: str
    source: DiffSource
    has_changes: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class ApplyResult:
    applied: bool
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
    extra: dict[str, str] = field(default_factory=dict)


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

    @abc.abstractmethod
    def confirm(self) -> None: ...

    @abc.abstractmethod
    def rollback(self) -> None:
        """Return the device to the configuration it had before apply()."""

    def __enter__(self) -> DeviceDriver:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
