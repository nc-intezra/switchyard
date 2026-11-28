"""Read-only NetBox REST client (NetBox 3.x and 4.x)."""

from collections.abc import Iterator
from typing import Any

import httpx

from switchyard.core.config import Settings


class NetBoxError(Exception):
    pass


def tls_verify_setting(value: str) -> bool | str:
    """'true'/'false', or a path to a CA bundle (e.g. the enterprise root)."""
    lowered = value.strip().lower()
    if lowered in ("true", "1", "yes", ""):
        return True
    if lowered in ("false", "0", "no"):
        return False
    return value


class NetBoxClient:
    page_size = 500

    def __init__(
        self,
        url: str,
        token: str,
        verify: bool | str = True,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._http = httpx.Client(
            base_url=url.rstrip("/"),
            headers={"Authorization": f"Token {token}", "Accept": "application/json"},
            verify=verify,
            transport=transport,
            timeout=timeout,
        )

    @classmethod
    def from_settings(
        cls, settings: Settings, transport: httpx.BaseTransport | None = None
    ) -> "NetBoxClient":
        if not settings.netbox_url or settings.netbox_token is None:
            raise NetBoxError("NetBox is not configured (SWITCHYARD_NETBOX_URL and _TOKEN)")
        return cls(
            settings.netbox_url,
            settings.netbox_token.get_secret_value(),
            verify=tls_verify_setting(settings.netbox_verify_tls),
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def _list(self, path: str, params: dict[str, Any] | None = None) -> Iterator[dict]:
        query: dict[str, Any] = {"limit": self.page_size, "offset": 0, **(params or {})}
        while True:
            try:
                resp = self._http.get(path, params=query)
            except httpx.HTTPError as exc:
                raise NetBoxError(f"can't reach NetBox: {exc}") from exc
            if resp.status_code in (401, 403):
                raise NetBoxError("NetBox rejected the API token")
            if resp.status_code >= 400:
                raise NetBoxError(f"NetBox returned {resp.status_code} for {path}")
            body = resp.json()
            yield from body.get("results", [])
            if not body.get("next"):
                return
            query["offset"] += query["limit"]

    def sites(self) -> Iterator[dict]:
        return self._list("/api/dcim/sites/")

    def racks(self) -> Iterator[dict]:
        return self._list("/api/dcim/racks/")

    def devices(self, statuses: list[str]) -> Iterator[dict]:
        return self._list("/api/dcim/devices/", {"status": statuses})
