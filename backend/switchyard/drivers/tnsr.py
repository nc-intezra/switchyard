"""Netgate TNSR through its RESTCONF API (RFC 8040).

The config is YANG data as JSON. A candidate is a JSON object whose top-level
keys are module-qualified containers, for example
{"netgate-interface:interfaces-config": {...}}.

- merge: each top-level container is PATCHed onto the running datastore.
- replace: the whole datastore is PUT.
- rollback: the config captured before apply is PUT back.

TNSR doesn't preview changes, so the dry-run compares the running config with
the config the change would produce.
"""

import copy
import difflib
import json
from typing import Any

import httpx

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

JSON_TYPE = "application/yang-data+json"
TEXT_DIFF_WARNING = (
    "TNSR can't preview changes, so this compares the running config with the result of "
    "the change. TNSR validates the data when it's applied."
)


def merge(base: Any, patch: Any) -> Any:
    """RFC 7396-style merge used to predict the result of a RESTCONF PATCH."""
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return copy.deepcopy(patch)
    out = copy.deepcopy(base)
    for key, value in patch.items():
        out[key] = merge(out.get(key), value)
    return out


def pretty(data: Any) -> list[str]:
    return json.dumps(data, indent=2, sort_keys=True).splitlines()


def parse_candidate(candidate: str) -> dict:
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise DriverError(
            f"TNSR candidates are RESTCONF JSON; this isn't valid JSON: {exc}"
        ) from None
    if not isinstance(data, dict) or not data:
        raise DriverError("a TNSR candidate must be a JSON object of top-level containers")
    bad = [k for k in data if ":" not in k]
    if bad:
        raise DriverError(f"top-level keys must be module-qualified (module:container): {bad}")
    return data


class TnsrDriver(DeviceDriver):
    platform = Platform.netgate_tnsr
    capabilities = Capabilities(device_side_diff=False, commit_confirm=False, rollback=True)

    def __init__(
        self,
        target: DeviceTarget,
        transport: httpx.BaseTransport | None = None,
        verify: bool | str = True,
        timeout: float = 30.0,
    ) -> None:
        super().__init__(target)
        self._transport = transport
        self._verify = verify
        self._timeout = timeout
        self._http: httpx.Client | None = None

    def connect(self) -> None:
        port = f":{self.target.port}" if self.target.port else ""
        self._http = httpx.Client(
            base_url=f"https://{self.target.host}{port}/restconf",
            auth=(self.target.username or "", self.target.password or ""),
            headers={"Accept": JSON_TYPE, "Content-Type": JSON_TYPE},
            verify=self._verify,
            transport=self._transport,
            timeout=self._timeout,
        )
        self._running()  # fail early if unreachable or unauthorised

    def close(self) -> None:
        if self._http is not None:
            self._http.close()
            self._http = None

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        if self._http is None:
            raise DriverError("not connected")
        try:
            resp = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise DriverError(f"can't reach {self.target.host}: {exc}") from exc
        if resp.status_code in (401, 403):
            raise DriverError("TNSR rejected the credentials")
        if resp.status_code >= 400:
            raise DriverError(f"TNSR returned {resp.status_code}: {resp.text[:2000]}")
        return resp

    def _running(self) -> dict:
        resp = self._request("GET", "/data", params={"content": "config"})
        body = resp.json() if resp.content else {}
        # RESTCONF wraps the datastore in {"ietf-restconf:data": {...}}.
        return body.get("ietf-restconf:data", body)

    def get_running_config(self) -> str:
        return json.dumps(self._running(), indent=2, sort_keys=True)

    def _predict(self, candidate: str, replace: bool) -> tuple[dict, dict, str]:
        data = parse_candidate(candidate)
        running = self._running()
        result = data if replace else merge(running, data)
        diff = "\n".join(
            difflib.unified_diff(
                pretty(running), pretty(result), "running", "after change", lineterm=""
            )
        )
        return data, running, diff

    def diff(self, candidate: str, *, replace: bool = False) -> DiffResult:
        _, _, diff = self._predict(candidate, replace)
        return DiffResult(
            diff=diff,
            source=DiffSource.text,
            has_changes=bool(diff),
            warnings=[TEXT_DIFF_WARNING],
        )

    def apply(
        self, candidate: str, *, replace: bool = False, confirm_timeout: int | None = None
    ) -> ApplyResult:
        if confirm_timeout:
            raise DriverError("TNSR does not support commit-confirm")
        data, _, diff = self._predict(candidate, replace)
        if not diff:
            return ApplyResult(diff="")
        if replace:
            self._request("PUT", "/data", json={"ietf-restconf:data": data})
        else:
            for key, value in data.items():
                self._request("PATCH", "/data", json={key: value})
        return ApplyResult(diff=diff)

    def rollback(self, previous_config: str) -> ApplyResult:
        return self.apply(previous_config, replace=True)
