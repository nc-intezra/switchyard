"""Pick the driver for a device."""

from collections.abc import Callable

from switchyard.core.config import Settings
from switchyard.drivers.base import DeviceDriver, DeviceTarget, DriverError, Platform
from switchyard.inventory.netbox import tls_verify_setting

DriverFactory = Callable[[DeviceTarget, Settings], DeviceDriver]


def default_factory(target: DeviceTarget, settings: Settings) -> DeviceDriver:
    if target.platform in (Platform.cisco_ios, Platform.cisco_nxos, Platform.juniper_junos):
        from switchyard.drivers.napalm_driver import NapalmDriver

        return NapalmDriver(target, timeout=settings.device_timeout_seconds)
    if target.platform == Platform.extreme_exos:
        from switchyard.drivers.exos import ExosDriver

        return ExosDriver(target, timeout=settings.device_timeout_seconds)
    if target.platform == Platform.netgate_tnsr:
        from switchyard.drivers.tnsr import TnsrDriver

        return TnsrDriver(
            target,
            verify=tls_verify_setting(settings.device_verify_tls),
            timeout=settings.device_timeout_seconds,
        )
    raise DriverError(f"{target.platform.value} isn't supported yet")


def capabilities(platform: Platform):
    """Capabilities without connecting, for the GUI and for validation."""
    from switchyard.drivers.base import Capabilities

    if platform in (Platform.cisco_ios, Platform.juniper_junos):
        return Capabilities(device_side_diff=True, commit_confirm=True, rollback=True)
    if platform == Platform.cisco_nxos:
        return Capabilities(device_side_diff=True, commit_confirm=False, rollback=True)
    if platform == Platform.extreme_exos:
        from switchyard.drivers.exos import ExosDriver

        return ExosDriver.capabilities
    if platform == Platform.netgate_tnsr:
        from switchyard.drivers.tnsr import TnsrDriver

        return TnsrDriver.capabilities
    return None
