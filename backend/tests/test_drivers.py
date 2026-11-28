"""Driver tests against recorded/faked device behaviour (no hardware)."""

import json

import httpx
import pytest

from switchyard.drivers.base import DeviceTarget, DiffSource, DriverError, Platform
from switchyard.drivers.exos import ExosDriver
from switchyard.drivers.napalm_driver import NapalmDriver
from switchyard.drivers.tnsr import TnsrDriver, merge


def target(platform, **kw):
    values = dict(hostname="dev1", host="192.0.2.1", platform=platform, username="u", password="p")
    values.update(kw)
    return DeviceTarget(**values)


def test_target_repr_hides_secrets():
    t = target(Platform.cisco_ios, password="hunter2", enable_secret="enable-me")
    assert "hunter2" not in repr(t)
    assert "enable-me" not in repr(t)


# --- NAPALM ------------------------------------------------------------------------


class FakeNapalm:
    instances: list["FakeNapalm"] = []

    def __init__(self, hostname, username, password, timeout, optional_args):
        self.args = dict(hostname=hostname, username=username, timeout=timeout, **optional_args)
        self.running = "Building configuration...\nCurrent configuration : 10 bytes\nhostname r1"
        self.loaded = None
        self.calls: list[str] = []
        self.fail_commit = False
        FakeNapalm.instances.append(self)

    def open(self):
        self.calls.append("open")

    def close(self):
        self.calls.append("close")

    def get_config(self, retrieve):
        return {"running": self.running}

    def load_merge_candidate(self, config):
        if "bogus" in config:
            raise ValueError("% Invalid input detected")
        self.loaded = ("merge", config)

    def load_replace_candidate(self, config):
        self.loaded = ("replace", config)

    def compare_config(self):
        mode, config = self.loaded
        return "" if config.strip() in self.running else f"+{config}"

    def discard_config(self):
        self.calls.append("discard")
        self.loaded = None

    def commit_config(self, message="", revert_in=None):
        if self.fail_commit:
            raise RuntimeError("commit check failed")
        self.calls.append(f"commit revert_in={revert_in}")

    def confirm_commit(self):
        self.calls.append("confirm")


@pytest.fixture
def napalm():
    FakeNapalm.instances.clear()
    return FakeNapalm


def test_napalm_diff_discards(napalm):
    drv = NapalmDriver(target(Platform.cisco_ios, port=2222, enable_secret="s"), napalm)
    with drv:
        result = drv.diff("ntp server 1.1.1.1")
    dev = napalm.instances[0]
    assert dev.args["port"] == 2222 and dev.args["secret"] == "s"
    assert result.has_changes and result.source == DiffSource.device
    assert result.diff == "+ntp server 1.1.1.1"
    assert dev.calls == ["open", "discard", "close"]


def test_napalm_no_changes_does_not_commit(napalm):
    drv = NapalmDriver(target(Platform.cisco_ios), napalm)
    with drv:
        assert drv.apply("hostname r1").diff == ""
    assert not any(c.startswith("commit") for c in napalm.instances[0].calls)


def test_napalm_apply_with_confirm(napalm):
    drv = NapalmDriver(target(Platform.juniper_junos), napalm)
    with drv:
        result = drv.apply("set system ntp server 1.1.1.1", confirm_timeout=300)
        drv.confirm()
    assert result.pending_confirm
    assert "commit revert_in=300" in napalm.instances[0].calls
    assert "confirm" in napalm.instances[0].calls


def test_napalm_nxos_refuses_confirm(napalm):
    drv = NapalmDriver(target(Platform.cisco_nxos), napalm)
    assert not drv.capabilities.commit_confirm
    with drv, pytest.raises(DriverError, match="commit-confirm"):
        drv.apply("feature bgp", confirm_timeout=60)
    assert "discard" in napalm.instances[0].calls


def test_napalm_rejected_candidate(napalm):
    with NapalmDriver(target(Platform.cisco_ios), napalm) as drv:
        with pytest.raises(DriverError, match="rejected the candidate"):
            drv.diff("bogus command")


def test_napalm_commit_failure_discards(napalm):
    with NapalmDriver(target(Platform.cisco_ios), napalm) as drv:
        napalm.instances[0].fail_commit = True
        with pytest.raises(DriverError, match="commit failed"):
            drv.apply("ntp server 1.1.1.1")
    assert "discard" in napalm.instances[0].calls


def test_napalm_ios_rollback_payload(napalm):
    seen = {}

    class Capture(FakeNapalm):
        def load_replace_candidate(self, config):
            seen["config"] = config
            super().load_replace_candidate(config)

    with NapalmDriver(target(Platform.cisco_ios), Capture) as drv:
        drv.rollback("Building configuration...\nCurrent configuration : 10 bytes\nhostname r0")
    assert seen["config"] == "hostname r0"


def test_napalm_connect_failure():
    class Down(FakeNapalm):
        def open(self):
            raise ConnectionRefusedError("refused")

    with pytest.raises(DriverError, match="can't connect"):
        NapalmDriver(target(Platform.cisco_ios), Down).connect()


# --- EXOS ----------------------------------------------------------------------------

EXOS_RUNNING = """#
# Module vlan configuration.
#
create vlan "users"
configure vlan users tag 10
"""


class FakeNetmiko:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.sent: list[str] = []
        self.saved = False

    def send_command(self, command, read_timeout=None):
        assert command == "show configuration"
        return EXOS_RUNNING

    def send_command_timing(self, command):
        self.sent.append(command)
        if "bogus" in command:
            return "\x07\nError: Invalid input detected at '^' marker."
        return ""

    def save_config(self):
        self.saved = True
        return "Configuration saved to primary.cfg successfully."

    def disconnect(self):
        pass


@pytest.fixture
def exos():
    holder = {}

    def handler(**kwargs):
        holder["conn"] = FakeNetmiko(**kwargs)
        return holder["conn"]

    return handler, holder


def test_exos_diff_lists_new_commands(exos):
    handler, holder = exos
    with ExosDriver(target(Platform.extreme_exos), handler) as drv:
        result = drv.diff('create vlan "users"\n# comment\ncreate vlan "voice"\n')
    assert holder["conn"].kwargs["device_type"] == "extreme_exos"
    assert result.diff == '+ create vlan "voice"'
    assert result.source == DiffSource.text
    assert result.warnings


def test_exos_apply_saves(exos):
    handler, holder = exos
    with ExosDriver(target(Platform.extreme_exos), handler) as drv:
        result = drv.apply('create vlan "voice"\nconfigure vlan voice tag 20')
    assert holder["conn"].sent == ['create vlan "voice"', "configure vlan voice tag 20"]
    assert holder["conn"].saved
    assert "saved" in result.output


def test_exos_error_stops_and_does_not_save(exos):
    handler, holder = exos
    with ExosDriver(target(Platform.extreme_exos), handler) as drv:
        with pytest.raises(DriverError, match="config not saved"):
            drv.apply("bogus one\ncreate vlan x")
    assert holder["conn"].sent == ["bogus one"]
    assert not holder["conn"].saved


def test_exos_refuses_replace_and_confirm(exos):
    handler, _ = exos
    with ExosDriver(target(Platform.extreme_exos), handler) as drv:
        with pytest.raises(DriverError, match="replacing"):
            drv.diff("x", replace=True)
        with pytest.raises(DriverError, match="commit-confirm"):
            drv.apply("x", confirm_timeout=60)
        with pytest.raises(DriverError, match="no automatic rollback"):
            drv.rollback("x")


# --- TNSR ---------------------------------------------------------------------------


class FakeTnsr:
    def __init__(self):
        self.data = {"netgate-interface:interfaces-config": {"interface": [{"name": "lan"}]}}
        self.requests: list[tuple[str, dict | None]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.startswith("/restconf/data")
        if request.headers["authorization"] != httpx.BasicAuth("u", "p")._auth_header:
            return httpx.Response(401)
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, body))
        if request.method == "GET":
            return httpx.Response(200, json={"ietf-restconf:data": self.data})
        if request.method == "PATCH":
            self.data = merge(self.data, body)
            return httpx.Response(204)
        if request.method == "PUT":
            self.data = body["ietf-restconf:data"]
            return httpx.Response(204)
        return httpx.Response(405)

    def transport(self):
        return httpx.MockTransport(self.handler)


NTP = json.dumps({"netgate-ntp:ntp-config": {"server": [{"name": "10.0.0.1"}]}})


def test_tnsr_diff_and_merge_apply():
    fake = FakeTnsr()
    with TnsrDriver(target(Platform.netgate_tnsr), transport=fake.transport()) as drv:
        result = drv.diff(NTP)
        assert result.has_changes and result.source == DiffSource.text
        assert '+  "netgate-ntp:ntp-config"' in result.diff
        assert fake.requests[-1][0] == "GET"
        applied = drv.apply(NTP)
    assert applied.diff == result.diff
    assert ("PATCH", json.loads(NTP)) in fake.requests
    assert "netgate-interface:interfaces-config" in fake.data  # merge kept it


def test_tnsr_rollback_puts_previous():
    fake = FakeTnsr()
    with TnsrDriver(target(Platform.netgate_tnsr), transport=fake.transport()) as drv:
        previous = drv.get_running_config()
        drv.apply(NTP)
        drv.rollback(previous)
    assert "netgate-ntp:ntp-config" not in fake.data
    assert fake.requests[-1][0] == "PUT"


def test_tnsr_validation_and_auth():
    fake = FakeTnsr()
    with TnsrDriver(target(Platform.netgate_tnsr), transport=fake.transport()) as drv:
        with pytest.raises(DriverError, match="valid JSON"):
            drv.diff("interface lan")
        with pytest.raises(DriverError, match="module-qualified"):
            drv.diff('{"ntp": {}}')
        with pytest.raises(DriverError, match="commit-confirm"):
            drv.apply(NTP, confirm_timeout=60)
    bad = TnsrDriver(target(Platform.netgate_tnsr, password="wrong"), transport=fake.transport())
    with pytest.raises(DriverError, match="credentials"):
        bad.connect()
