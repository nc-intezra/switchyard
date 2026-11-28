"""An in-memory network for change tests. Each host has a set of config lines."""

from dataclasses import dataclass, field

from switchyard.drivers.base import (
    ApplyResult,
    Capabilities,
    DeviceDriver,
    DeviceTarget,
    DiffResult,
    DiffSource,
    DriverError,
)
from switchyard.drivers.registry import capabilities


@dataclass
class FakeDevice:
    config: list[str] = field(default_factory=lambda: ["hostname x"])
    pending: list[str] | None = None  # config to revert to, while a confirm timer runs
    unreachable: bool = False
    reject: bool = False
    logins: list[tuple[str | None, str | None]] = field(default_factory=list)


class FakeNetwork:
    def __init__(self) -> None:
        self.devices: dict[str, FakeDevice] = {}

    def device(self, host: str) -> FakeDevice:
        return self.devices.setdefault(host, FakeDevice())

    def factory(self, target: DeviceTarget, settings) -> DeviceDriver:
        return FakeDriver(target, self)


class FakeDriver(DeviceDriver):
    def __init__(self, target: DeviceTarget, network: FakeNetwork) -> None:
        super().__init__(target)
        self.platform = target.platform
        self.capabilities = capabilities(target.platform) or Capabilities(False, False, False)
        self.dev = network.device(target.host)

    def connect(self) -> None:
        if self.dev.unreachable:
            raise DriverError(f"can't connect to {self.target.host}: timed out")
        self.dev.logins.append((self.target.username, self.target.password))

    def close(self) -> None:
        pass

    def get_running_config(self) -> str:
        return "\n".join(self.dev.config)

    def _result(self, candidate: str, replace: bool) -> list[str]:
        lines = [x.strip() for x in candidate.splitlines() if x.strip()]
        if replace:
            return lines
        return self.dev.config + [x for x in lines if x not in self.dev.config]

    def _diff(self, before: list[str], after: list[str]) -> str:
        out = [f"- {x}" for x in before if x not in after]
        out += [f"+ {x}" for x in after if x not in before]
        return "\n".join(out)

    def diff(self, candidate: str, *, replace: bool = False) -> DiffResult:
        diff = self._diff(self.dev.config, self._result(candidate, replace))
        return DiffResult(diff=diff, source=DiffSource.device, has_changes=bool(diff))

    def apply(self, candidate, *, replace=False, confirm_timeout=None) -> ApplyResult:
        if self.dev.reject:
            raise DriverError("the device rejected the candidate: % Invalid input")
        after = self._result(candidate, replace)
        diff = self._diff(self.dev.config, after)
        if confirm_timeout:
            self.dev.pending = list(self.dev.config)
        self.dev.config = after
        return ApplyResult(diff=diff, pending_confirm=bool(confirm_timeout))

    def confirm(self) -> None:
        if self.dev.pending is None:
            raise DriverError("nothing to confirm")
        self.dev.pending = None

    def rollback(self, previous_config: str) -> ApplyResult:
        if not self.capabilities.rollback:
            raise DriverError(f"{self.platform.value} has no automatic rollback")
        return self.apply(previous_config, replace=True)
