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

## Run it

```sh
cp .env.example .env    # set the DB password, secret key and bootstrap admin
docker compose up --build
```

Open http://localhost:8080 and sign in with the bootstrap admin.

`/metrics` is served without authentication so Prometheus can scrape it.
If the web port is reachable by untrusted clients, restrict `/metrics` at
your reverse proxy.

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

## License

GPL-3.0. See [LICENSE](LICENSE).
