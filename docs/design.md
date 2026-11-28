# Switchyard design

Status: draft for v1.0.0 · Last updated 2026-11-28

Switchyard lets infrastructure engineers change the configuration of enterprise
switches and routers, one device or a whole group at a time, and see a dry-run
of what a change will do before it is applied.

## 1. Goals for v1.0.0

1. **Authentication**: local accounts and AD/LDAP, with role-based access.
2. **Configuration**: push a change to one device or a group, with a dry-run
   diff first, over direct SSH/API drivers or an Ansible runner.
3. **GUI**: a live web UI, including a configurable datacenter grid map that
   shows where a rack lives, using TIA-606-C identifiers.

Supported platforms for v1.0.0: Cisco IOS / IOS-XE, Cisco NX-OS, Juniper Junos,
Extreme EXOS, Netgate TNSR. UniFi OS is a stretch goal for v1.1.

### Out of scope for v1.0.0 (planned later)

- Detecting conflicting settings, syntax problems and risky changes.
- L1–L7 connectivity paths from NetBox and other sources of truth.
- Zabbix integration (a Prometheus `/metrics` endpoint ships from day one).

## 2. Architecture

```
 Browser (React SPA)
        │  HTTPS, JSON, bearer token
        ▼
 Caddy (TLS, static GUI, reverse proxy)
        │
        ▼
 FastAPI app ─────────── OpenAPI spec at /api/openapi.json
   │   │   │
   │   │   └── /metrics (Prometheus)
   │   └────── Auth: local (argon2) │ LDAP/AD (ldap3)
   │
   ├── Inventory service ◄──── NetBox REST API (sync)
   ├── Change service ───────► Job workers ──► Drivers ──► devices
   │                                        └► Ansible runner
   └── PostgreSQL (users, audit log, inventory cache, changes, jobs)
```

| Layer | Choice | Why |
| --- | --- | --- |
| API | Python 3.12+, FastAPI | OpenAPI spec generated from the code, async, typed |
| Data | PostgreSQL, SQLAlchemy 2, Alembic | Durable audit trail and change history, real migrations |
| Device access | NAPALM, Netmiko, httpx (RESTCONF), ansible-runner | Best-supported network automation libraries |
| Jobs | Worker pool in the API process for v1; a queue (e.g. Redis + arq) if group pushes outgrow it | Keep v1 deployable as two containers |
| Frontend | React + TypeScript, Vite | Agreed stack |
| Web / TLS | Caddy | Serves the GUI and terminates TLS with local-CA, ACME or enterprise-CA certificates |
| Packaging | Docker images, Docker Compose | One-command deploy |

## 3. Authentication and authorization

- **Local accounts**: argon2 password hashes. A first admin is created from
  environment variables on first start (`SWITCHYARD_BOOTSTRAP_ADMIN_*`).
- **LDAP / Active Directory**: Switchyard binds with a service account, finds
  the user by `sAMAccountName` (configurable filter), then binds as the user to
  check the password. Group membership (`memberOf`) maps to roles through
  configured group DNs. LDAP users get a shadow row in `users` so the audit log
  and preferences have something to point at; their password is never stored.
- **Order**: when LDAP is enabled, local accounts are tried first, then LDAP.
  A local account always wins over an LDAP account with the same name, so the
  bootstrap admin keeps working if the directory is down.
- **Sessions**: the API issues a short-lived signed JWT (default 60 minutes)
  used as a bearer token by both the GUI and scripts. Long-lived API tokens for
  automation are planned for a later step.
- **Roles** (ordered, each includes the ones before it):
  - `viewer`: read inventory, configs, diffs and audit log.
  - `operator`: run dry-runs and apply changes.
  - `admin`: manage users, settings, integrations.

## 4. Audit log

Every security-relevant or state-changing action writes an append-only row:
who, what action, which target, outcome, client address, timestamp and a JSON
detail blob. Login successes and failures are recorded from step 1. Config
pushes will record the diff that was applied and the per-device result.

## 5. Device driver interface

All platforms implement one interface, so the change service, dry-run and
GUI never branch on vendor. Defined in `backend/switchyard/drivers/base.py`:

| Method | Purpose |
| --- | --- |
| `connect()` / `close()` | Open and close the session |
| `get_running_config()` | Current config as text |
| `diff(candidate)` | Dry-run: what would change, without changing anything |
| `apply(candidate, confirm_timeout)` | Apply; where supported, auto-revert unless confirmed |
| `confirm()` | Keep an applied change |
| `rollback()` | Revert to the config before `apply` |
| `capabilities` | What the platform supports natively (device-side diff, commit-confirm, rollback) |

How each platform is driven:

| Platform | Transport | Dry-run | Rollback |
| --- | --- | --- | --- |
| Juniper Junos | NAPALM (NETCONF) | Device-side load + compare, then discard | Saved config replace; `commit confirmed` |
| Cisco IOS / IOS-XE | NAPALM (SSH, SCP) | NAPALM `compare_config` | Saved config via `configure replace`; `revert timer` |
| Cisco NX-OS | NAPALM `nxos_ssh` | NAPALM `compare_config` | Saved config via checkpoint replace |
| Extreme EXOS | Netmiko (SSH), custom driver | Switchyard-side text diff (new commands) | None: undo with a new change |
| Netgate TNSR | RESTCONF (httpx) | Switchyard-side diff of the JSON data | Saved config `PUT` back |
| UniFi OS (v1.1) | UniFi controller API | Controller-side preview | Controller backup |

Where the device can't compute a diff itself, the GUI labels the dry-run as a
"text diff" so engineers know it was not validated on the device.

Drivers are tested against recorded device output (fixtures), since CI has no
lab hardware. A later step can add a lab test target (containerlab with vJunos
or similar) for the platforms that have virtual images.

Before applying, Switchyard saves each device's running config (encrypted,
like credentials) and runs the diff again. If the diff no longer matches the
dry-run, the device changed in the meantime and is marked "changed since
dry-run" instead of being applied. Rollback replaces the config with the saved
one. Commit-confirm (IOS and Junos) asks the device to revert by itself after
1 to 60 minutes unless the change is confirmed in Switchyard.

Ansible is an alternate runner behind the same change service: a change can
target a playbook instead of a driver, and the result is recorded the same way.
It moved out of step 3 into a follow-up, because the direct drivers cover all
five v1 platforms.

## 6. Inventory and groups

NetBox is the source of truth. A sync job pulls sites, locations, racks,
devices, platforms, roles and tags, and Switchyard keeps a read-only cache.
Groups are saved filters over NetBox fields (site, location, role, tag,
tenant), which covers grouping by location, use case and enclave without
duplicating it. Devices not yet in NetBox can be added to a small local
inventory.

Device credentials are stored in Switchyard's database in an encrypted field,
never in NetBox. Values are encrypted with authenticated encryption (Fernet from
the `cryptography` library) using a key from `SWITCHYARD_CREDENTIAL_KEY`, kept
outside the database. The API accepts credentials but never returns them, and
the key can be rotated by re-encrypting stored values with a new one.

## 7. Change workflow

1. Operator picks a target: a device or a group.
2. Operator supplies a candidate: a config snippet to merge, or a full config
   to replace. (Templates rendered per device with NetBox data come later.)
3. Switchyard runs `diff` on every target and shows per-device results.
4. Operator applies. Switchyard applies with a concurrency limit and an
   optional stop-on-first-failure, using commit-confirm where available.
5. Results, diffs and outcomes are stored on the change record and audit log.

Applying a change does not need a second person's approval. Every apply is
always written to the audit log: who applied it, when, from where, which
devices, the diff applied to each, and each device's result. Dry-runs and
rollbacks are logged too.

## 8. Datacenter map (TIA-606-C)

Rack locations use TIA-606-C grid identifiers: floor space and grid
coordinates, `fs.XXYY` (for example `1A.AJ05` for floor 1, room A, column AJ,
row 05). Columns are one or two letters, rows two digits.

A floor plan is one room (floor space) at a site: its first column and column
count, first row and row count, and which cells are not rack positions (cold
and hot aisles, cooling, power, walls or columns, doors, reserved space).
Admins create and edit plans in the Map tab and mark cells by clicking them.

Each rack's position comes from its NetBox facility ID when that is a
TIA-606-C ID, or from a position set in Switchyard, which overrides NetBox and
survives syncs. An ID with a floor space goes to the plan for that floor space
at the rack's site; an ID without one uses the plan whose NetBox location
matches the rack's. Racks that can't be placed are listed under the map with
the reason (not a TIA-606-C ID, no plan for the room, outside the grid, on a
marked cell, or a cell another rack already holds).

Clicking a rack shows its devices top of rack first and starts a change for
them. Rack links elsewhere in the GUI open the map on that rack.

## 9. Observability and API

- OpenAPI spec at `/api/openapi.json`, interactive docs at `/api/docs`.
- Prometheus metrics at `/metrics`, which requires a per-user API token
  (`Authorization: Bearer`, stored as a SHA-256 hash, managed from the account
  panel opened by clicking the username): HTTP request counts and latency, login
  outcomes, and (later) change and job counts per platform and outcome.
- Health check at `/api/health`.

## 10. TLS

The `web` container runs Caddy and terminates TLS for the GUI and API. The
certificate source is chosen with `SWITCHYARD_TLS_MODE`:

- `internal`: Caddy's local CA. Works out of the box; clients must trust its root.
- `acme`: any ACME CA, public or enterprise (step-ca, AD CS behind an ACME
  gateway, Vault PKI), with an optional private root for the ACME endpoint.
- `files`: a certificate and key issued by the enterprise CA, mounted read-only.
- `off`: plain HTTP when an existing proxy terminates TLS.

The mode is validated at container start, so a missing certificate fails
loudly instead of serving the wrong one. CI starts the image in each mode and
checks the served certificate.

## 11. Delivery plan

| Step | Scope |
| --- | --- |
| 1 | This document, repo scaffold, auth (local + LDAP, roles), audit log, metrics, frontend login, GUI TLS, Docker Compose, CI |
| 2 | NetBox sync, groups, local inventory, encrypted device credentials |
| 3 | Driver interface implementations, dry-run, apply, rollback (Ansible runner moved to a follow-up) |
| 4 | GUI polish (overview, light/dark/system themes, start changes from devices, groups and racks), TIA-606-C datacenter map |

Every pull request includes a screenshot of the functionality it adds or
removes (see `.github/pull_request_template.md`).
