# Switchyard

Switchyard is a web GUI for configuring enterprise switches and routers, one
device or a whole group at a time, with a dry-run of every change before it is
applied.

Planned v1.0.0 platforms: Cisco IOS / IOS-XE, Cisco NX-OS, Juniper Junos,
Extreme EXOS and Netgate TNSR. See [docs/design.md](docs/design.md) for the
architecture, the device driver interface and the delivery plan.

## What works today (step 1)

- Local accounts and Active Directory / LDAP sign-in, with `viewer`,
  `operator` and `admin` roles mapped from directory groups
- Admin API for local users
- Append-only audit log of sign-ins and user changes
- OpenAPI spec at `/api/openapi.json`, interactive docs at `/api/docs`
- Prometheus metrics at `/metrics`
- React GUI with sign-in and the audit log
- HTTPS for the GUI through Caddy, with a cert from Caddy's local CA, over
  ACME (Let's Encrypt or an enterprise ACME CA), or from files your enterprise
  CA issued

![Audit log](docs/screenshots/step1/3-audit-log.png)

## Run it

```sh
cp .env.example .env    # set the DB password, secret key and bootstrap admin
docker compose up --build
```

Open `https://<SWITCHYARD_HOSTNAME>` and sign in with the bootstrap admin.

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

`/metrics` is served without authentication so Prometheus can scrape it.
If the GUI is reachable by untrusted clients, limit who can reach `/metrics`,
for example with a firewall rule or a `remote_ip` matcher in
`frontend/caddy/entrypoint.sh`.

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
