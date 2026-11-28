# Switchyard

Switchyard is a web GUI for configuring enterprise switches and routers, one
device or a whole group at a time, with a dry-run of every change before it is
applied.

Platforms: Cisco IOS / IOS-XE, Cisco NX-OS, Juniper Junos, Extreme EXOS and
Netgate TNSR. The current release is 1.1.0; see
[Releases](https://github.com/nc-intezra/switchyard/releases) for the .deb and
.rpm packages and the release notes. See [docs/design.md](docs/design.md) for the
architecture, the device driver interface and the delivery plan.

**Guides:** the [Administrator](docs/guides/admin/guide.md),
[Operator](docs/guides/operator/guide.md) and [User](docs/guides/user/guide.md)
guides. Each release has them as PDFs with a cover, contents and index; see
[docs/guides](docs/guides/README.md) to build them.

## What works today (step 1)

- Local accounts and Active Directory / LDAP sign-in, with `viewer`,
  `operator` and `admin` roles mapped from directory groups
- Admin API for local users
- Append-only audit log of sign-ins and user changes
- OpenAPI spec at `/api/openapi.json`, interactive docs at `/api/docs`
- Prometheus metrics at `/metrics`, protected by per-user API tokens
- React GUI with sign-in and the audit log
- HTTPS for the GUI through Caddy, with a cert from Caddy's local CA, over
  ACME (Let's Encrypt or an enterprise ACME CA), or from files your enterprise
  CA issued

![Audit log](docs/screenshots/step1/3-audit-log.png)

### Step 2: NetBox inventory, groups and credentials

- Sites, racks and devices sync from NetBox on start, every 15 minutes, and
  on demand from the External services tab, which also shows sync history.
  Devices removed from NetBox are hidden but kept for history.
- NetBox platforms map to Switchyard platforms; unmapped ones are flagged.
- Local devices for anything not in NetBox yet.
- Device groups are saved filters (site, location, rack, role, tag, tenant,
  platform, status) with a live preview, so they follow NetBox changes.
- Device credentials are encrypted in the database and never returned by
  the API. Every change is in the audit log.

![Devices](docs/screenshots/step2/1-devices.png)

### Step 3: changes with dry-run, apply and rollback

- A change is a config snippet (merge) or a full config (replace) for hand-picked
  devices or a group. Saving it changes nothing on the devices.
- The dry-run asks every device what would change and shows each diff. IOS,
  NX-OS and Junos compute it on the device through NAPALM; EXOS (SSH) and TNSR
  (RESTCONF) get a text comparison, labelled as such.
- Apply runs on the devices the dry-run said would change, a few at a time,
  optionally stopping at the first failure. A device whose config changed since
  the dry-run is skipped. Any operator can apply; there is no second approval.
- Commit-confirm on IOS and Junos: the device reverts by itself unless you
  confirm in time. Rollback restores the config saved before the change
  (all platforms except EXOS).
- Every create, dry-run, apply, confirm and rollback is in the audit log, with
  the diff applied to each device.

Drivers are tested against faked device responses; they have not been run
against real hardware yet.

![Dry-run before apply](docs/screenshots/step3/3-dry-run-and-apply.png)

### Step 4: datacenter map and GUI polish

- A **Map** tab draws each room as a TIA-606-C grid. Racks are placed from their
  NetBox facility ID (`1A.AJ05`), or from a position set in Switchyard. Admins
  lay out rooms and mark aisles, cooling, power, walls and doors.
- Click a rack to see its devices and start a change for them. Racks that
  can't be placed are listed with the reason.
- Start a change from selected devices, a group or a rack.
- An Overview page with device, change and NetBox status, and a warning when a
  change is waiting for its commit-confirm.
- Light, dark or follow-system theme from the sun/moon icon in the top bar.

![Datacenter map](docs/screenshots/step4/3-map.png)

## Run it

### From a .deb or .rpm

```sh
sudo apt install ./switchyard_1.1.0-1_amd64.deb      # or: sudo dnf install ./switchyard-1.1.0-1.x86_64.rpm
sudoedit /etc/switchyard/switchyard.env            # database, hostname, TLS, first admin
sudo systemctl enable --now switchyard.target
```

The packages bundle Python, the GUI and Caddy and need PostgreSQL. Full steps:
[packaging/README.md](packaging/README.md).

### With Docker Compose

```sh
cp .env.example .env    # set the DB password, secret key and bootstrap admin
docker compose up --build
```

Open `https://<SWITCHYARD_HOSTNAME>` and sign in with the bootstrap admin.

Set `SWITCHYARD_CREDENTIAL_KEY` before storing device credentials, and back
it up. `SWITCHYARD_NETBOX_URL` and `SWITCHYARD_NETBOX_TOKEN` turn on the NetBox
sync. See `.env.example` for the other options.

## TLS for the GUI

The `web` container runs Caddy, which serves the GUI, proxies the API and
terminates TLS. Pick a mode with `SWITCHYARD_TLS_MODE` in `.env`:

| Mode | Certificate comes from | You provide |
| --- | --- | --- |
| `internal` (default) | Caddy's own local CA | Nothing. Distribute the CA root (below) so browsers trust it |
| `acme` | An ACME CA: Let's Encrypt, or an enterprise one such as step-ca, AD CS with an ACME gateway, or Vault PKI | `SWITCHYARD_ACME_CA` (directory URL, empty for Let's Encrypt), optional `SWITCHYARD_ACME_EMAIL`, and `SWITCHYARD_ACME_CA_ROOT` if the CA's root isn't publicly trusted |
| `files` | Your enterprise CA, issued out of band | `certs/tls.crt` (cert plus intermediates) and `certs/tls.key`. See [certs/README.md](certs/README.md) |
| `off` | Nobody: plain HTTP on port 80 | TLS at another proxy in front of Switchyard |

In every TLS mode, HTTP on port 80 redirects to HTTPS, and Caddy renews
`internal` and `acme` certificates on its own.

To get the `internal` CA root for your browsers or a GPO:

```sh
docker compose cp web:/data/caddy/pki/authorities/local/root.crt switchyard-root.crt
```

The `caddy_data` volume holds that CA and any issued certificates. Back it up
and don't delete it, or every client will need the new root.

## Prometheus metrics

`/metrics` needs a per-user API token, sent as `Authorization: Bearer <token>`.
Requests without a valid token get `401`.

1. In the GUI, click your username in the top bar and choose **Generate token**
   under *Metrics API token*. Copy it: it is shown only once. Switchyard stores
   only a SHA-256 hash of it.
2. Save it where Prometheus can read it, for example
   `/etc/prometheus/switchyard.token` (mode `0400`, owned by the Prometheus user).
3. Add a scrape job:

```yaml
scrape_configs:
  - job_name: switchyard
    scheme: https
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/switchyard.token
    static_configs:
      - targets: ['switchyard.example.com']
    # With the default `internal` TLS mode, trust Caddy's root (see above):
    # tls_config:
    #   ca_file: /etc/prometheus/switchyard-root.crt
```

Check it with `curl -H "Authorization: Bearer $(cat switchyard.token)" https://switchyard.example.com/metrics`.

Each user has at most one token. **Regenerate** replaces it (the old one stops
working at once) and **Revoke** removes it. An admin can revoke anyone's token
with `DELETE /api/users/{id}/api-token`. Creating, regenerating and revoking a
token are recorded in the audit log. A token only opens `/metrics`, not the rest
of the API, and stops working when its user is disabled. Any role can have one,
so a dedicated low-privilege `viewer` account for Prometheus works well.

## Develop

Backend (Python 3.12+):

```sh
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
# Run against a local Postgres, or SQLite for a quick look:
export SWITCHYARD_DATABASE_URL=sqlite:///./dev.db
export SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME=admin SWITCHYARD_BOOTSTRAP_ADMIN_PASSWORD=dev-password-123
alembic upgrade head
uvicorn --factory switchyard.main:app --reload
```

To try the NetBox sync without a NetBox, run the fake one the tests use and
point Switchyard at it:

```sh
uvicorn tests.fake_netbox:app --port 8001 &
export SWITCHYARD_NETBOX_URL=http://localhost:8001 SWITCHYARD_NETBOX_TOKEN=fake-netbox-token
export SWITCHYARD_CREDENTIAL_KEY=$(python -m switchyard.cli generate-key)
```

Frontend (Node 22):

```sh
cd frontend
npm install
npm run dev    # http://localhost:5173, proxies /api to :8000
```

After changing models, create a migration with
`alembic revision --autogenerate -m "what changed"`.

## Contributing

Every pull request must include a screenshot of the functionality it adds
or removes. The pull request template has a section for it.

## License

GPL-3.0. See [LICENSE](LICENSE).
