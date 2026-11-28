"""Cisco IOS / IOS-XE, Cisco NX-OS and Juniper Junos through NAPALM.

Device requirements (from NAPALM):
- IOS: SCP server enabled (`ip scp server enable`) and the `archive` feature
  for replace, rollback and commit-confirm.
- NX-OS: SSH; checkpoints are used for replace.
- Junos: NETCONF over SSH (`set system services netconf ssh`).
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

NAPALM_NAMES = {
    Platform.cisco_ios: "ios",
    Platform.cisco_nxos: "nxos_ssh",
    Platform.juniper_junos: "junos",
}


def _napalm_class(platform: Platform):
    from napalm import get_network_driver  # imported lazily: it is slow to import

    return get_network_driver(NAPALM_NAMES[platform])


class NapalmDriver(DeviceDriver):
    def __init__(self, target: DeviceTarget, napalm_class: Any = None, timeout: int = 60) -> None:
        super().__init__(target)
        self.platform = target.platform
        self.capabilities = Capabilities(
            device_side_diff=True,
            commit_confirm=target.platform in (Platform.cisco_ios, Platform.juniper_junos),
            rollback=True,
        )
        self._cls = napalm_class or _napalm_class(target.platform)
        self._timeout = timeout
        self._dev = None

    def _new_device(self):
        optional: dict[str, Any] = {}
        if self.target.port:
            optional["port"] = self.target.port
        if self.target.enable_secret:
            optional["secret"] = self.target.enable_secret
        return self._cls(
            hostname=self.target.host,
            username=self.target.username,
            password=self.target.password,
            timeout=self._timeout,
            optional_args=optional,
        )

    def connect(self) -> None:
        self._dev = self._new_device()
        try:
            self._dev.open()
        except Exception as exc:
            self._dev = None
            raise DriverError(f"can't connect to {self.target.host}: {exc}") from exc

    def close(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            finally:
                self._dev = None

    @property
    def dev(self):
        if self._dev is None:
            raise DriverError("not connected")
        return self._dev

    def get_running_config(self) -> str:
        try:
            return self.dev.get_config(retrieve="running")["running"]
        except Exception as exc:
            raise DriverError(f"can't read the running config: {exc}") from exc

    def _load(self, candidate: str, replace: bool) -> str:
        try:
            if replace:
                self.dev.load_replace_candidate(config=candidate)
            else:
                self.dev.load_merge_candidate(config=candidate)
            return self.dev.compare_config() or ""
        except Exception as exc:
            self._discard()
            raise DriverError(f"the device rejected the candidate: {exc}") from exc

    def _discard(self) -> None:
        try:
            self.dev.discard_config()
        except Exception:
            pass

    def diff(self, candidate: str, *, replace: bool = False) -> DiffResult:
        diff = self._load(candidate, replace)
        self._discard()
        return DiffResult(diff=diff, source=DiffSource.device, has_changes=bool(diff.strip()))

    def apply(
        self, candidate: str, *, replace: bool = False, confirm_timeout: int | None = None
    ) -> ApplyResult:
        diff = self._load(candidate, replace)
        if not diff.strip():
            self._discard()
            return ApplyResult(diff="")
        if confirm_timeout and not self.capabilities.commit_confirm:
            self._discard()
            raise DriverError(f"{self.platform.value} does not support commit-confirm")
        try:
            if confirm_timeout:
                self.dev.commit_config(message="Switchyard", revert_in=confirm_timeout)
            else:
                self.dev.commit_config(message="Switchyard")
        except Exception as exc:
            self._discard()
            raise DriverError(f"commit failed: {exc}") from exc
        return ApplyResult(diff=diff, pending_confirm=bool(confirm_timeout))

    def confirm(self) -> None:
        try:
            self.dev.confirm_commit()
        except Exception as exc:
            raise DriverError(f"confirm failed: {exc}") from exc

    def rollback(self, previous_config: str) -> ApplyResult:
        if self.platform == Platform.cisco_ios:
            # "show running-config" adds a header that configure replace rejects.
            previous_config = "\n".join(
                line
                for line in previous_config.splitlines()
                if not line.startswith(("Building configuration", "Current configuration"))
            )
        return self.apply(previous_config, replace=True)
