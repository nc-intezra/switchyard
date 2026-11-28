"""A small stand-in for the NetBox REST API, shaped like NetBox 4.x responses.

Used by the tests through httpx.MockTransport, and runnable as a server for
local development and screenshots:

    uvicorn tests.fake_netbox:app --port 8001
"""

import copy
import json
from urllib.parse import parse_qs, urlparse

import httpx

TOKEN = "fake-netbox-token"


def _site(id_, name, slug, region):
    return {"id": id_, "name": name, "slug": slug, "region": {"name": region}, "description": ""}


def _rack(id_, name, site, location, facility):
    return {
        "id": id_,
        "name": name,
        "site": {"id": site},
        "location": {"name": location} if location else None,
        "facility_id": facility,
        "u_height": 42,
    }


def _dev(id_, name, ip, platform, role, site, rack, pos, tags, tenant=None, status="active"):
    return {
        "id": id_,
        "name": name,
        "primary_ip": {"address": f"{ip}/24"} if ip else None,
        "platform": {"slug": platform, "name": platform} if platform else None,
        "role": {"slug": role, "name": role},
        "status": {"value": status, "label": status.title()},
        "tenant": {"slug": tenant, "name": tenant} if tenant else None,
        "tags": [{"slug": t, "name": t} for t in tags],
        "serial": f"SN{id_:05d}",
        "site": {"id": site},
        "rack": {"id": rack} if rack else None,
        "position": pos,
    }


SITES = [
    _site(1, "Denver DC1", "den-dc1", "US-West"),
    _site(2, "Ashburn DC2", "ash-dc2", "US-East"),
]
RACKS = [
    _rack(10, "R101", 1, "Hall A", "1A.AJ05"),
    _rack(11, "R102", 1, "Hall A", "1A.AJ06"),
    _rack(20, "R201", 2, "Cage 4", "2B.BC12"),
]
DEVICES = [
    _dev(100, "den-core-01", "10.10.0.1", "nxos", "core-switch", 1, 10, 40, ["enclave-red"]),
    _dev(101, "den-core-02", "10.10.0.2", "nxos", "core-switch", 1, 11, 40, ["enclave-red"]),
    _dev(
        102, "den-acc-01", "10.10.1.11", "cisco-ios", "access-switch", 1, 10, 30, ["enclave-blue"]
    ),
    _dev(103, "den-acc-02", "10.10.1.12", "exos", "access-switch", 1, 11, 30, ["enclave-blue"]),
    _dev(
        104,
        "den-edge-01",
        "10.10.9.1",
        "junos",
        "edge-router",
        1,
        10,
        20,
        ["enclave-red", "internet"],
    ),
    _dev(105, "den-fw-01", "10.10.9.5", "tnsr", "firewall", 1, 11, 20, ["internet"]),
    _dev(
        200, "ash-core-01", "10.20.0.1", "junos", "core-switch", 2, 20, 40, ["enclave-red"], "ops"
    ),
    _dev(
        201, "ash-acc-01", "10.20.1.11", "exos", "access-switch", 2, 20, 30, ["enclave-blue"], "ops"
    ),
    _dev(202, "ash-ap-ctrl", "10.20.5.2", "unifi", "wireless", 2, None, None, []),
    _dev(203, "ash-lab-01", None, "arista-eos", "lab", 2, None, None, ["lab"], status="planned"),
    _dev(204, None, "10.20.9.9", None, "patch-panel", 2, 20, 1, []),
]


class FakeNetBox:
    def __init__(self) -> None:
        self.sites = copy.deepcopy(SITES)
        self.racks = copy.deepcopy(RACKS)
        self.devices = copy.deepcopy(DEVICES)
        self.requests = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if request.headers.get("Authorization") != f"Token {TOKEN}":
            return httpx.Response(403, json={"detail": "Invalid token"})
        url = urlparse(str(request.url))
        params = parse_qs(url.query)
        data = {
            "/api/dcim/sites/": self.sites,
            "/api/dcim/racks/": self.racks,
            "/api/dcim/devices/": self.devices,
        }.get(url.path)
        if data is None:
            return httpx.Response(404, json={"detail": "Not found"})
        if "status" in params:
            data = [d for d in data if d["status"]["value"] in params["status"]]
        limit = int(params.get("limit", ["50"])[0])
        offset = int(params.get("offset", ["0"])[0])
        page = data[offset : offset + limit]
        more = offset + limit < len(data)
        return httpx.Response(
            200,
            json={
                "count": len(data),
                "next": f"{url.path}?limit={limit}&offset={offset + limit}" if more else None,
                "previous": None,
                "results": page,
            },
        )

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


async def app(scope, receive, send):
    """Minimal ASGI wrapper around FakeNetBox for running it as a server."""
    assert scope["type"] == "http"
    fake = _server_state
    request = httpx.Request(
        scope["method"],
        f"http://fake{scope['path']}?{scope['query_string'].decode()}",
        headers=[(k.decode(), v.decode()) for k, v in scope["headers"]],
    )
    resp = fake.handler(request)
    body = json.dumps(resp.json()).encode()
    await send(
        {
            "type": "http.response.start",
            "status": resp.status_code,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": body})


_server_state = FakeNetBox()
