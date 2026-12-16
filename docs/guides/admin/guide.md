---
title: Administrator Guide
subtitle: Installing, configuring and running Switchyard
audience: Administrators (the admin role) and the engineers who install and run the Switchyard server
---

# About this guide

This guide is for the people who install Switchyard, connect it to the
directory, NetBox and the network, and keep it running. It also covers the
tasks only the `admin` role can do in the GUI and the API.

If you make changes to devices, read the *Operator Guide*. If you only need to
look things up, read the *User Guide*.

## What Switchyard is
<!-- index: Switchyard!overview; architecture -->

Switchyard is a web GUI for changing the configuration of enterprise switches
and routers, one device or a whole group at a time. Every change gets a
dry-run first, which asks each device what would change and shows the diff.
Only then can it be applied.

Version 1.1.1 supports these platforms:

| Platform | How Switchyard talks to it |
| --- | --- |
| Cisco IOS / IOS-XE | NAPALM over SSH and SCP |
| Cisco NX-OS | NAPALM `nxos_ssh` over SSH |
| Juniper Junos | NAPALM over NETCONF |
| Extreme EXOS | Netmiko over SSH |
| Netgate TNSR | RESTCONF over HTTPS |

A Switchyard server has three parts:

- **switchyard-api**: the Python (FastAPI) application. It holds the business
  logic, talks to devices, NetBox and the directory, and listens on
  `127.0.0.1:8000`.
- **switchyard-web**: Caddy. It serves the GUI, terminates HTTPS, and passes
  `/api/*` and `/metrics` to the API.
- **PostgreSQL**: users, the audit log, the inventory cache, changes and the
  configs saved before each change.

```
 Browser ──HTTPS──► switchyard-web (Caddy) ──► switchyard-api ──► PostgreSQL
                                                   │
                       NetBox ◄── REST ────────────┤
                       AD / LDAP ◄── LDAPS ────────┤
                       Devices ◄── SSH, NETCONF, RESTCONF
```

## Roles
<!-- index: roles; viewer role; operator role; admin role; permissions -->

Every account has one of three roles. Each role can do everything the role
before it can.

| Role | Can |
| --- | --- |
| `viewer` | Read devices, groups, the map, changes and their diffs, NetBox sync status and the audit log |
| `operator` | Everything a viewer can, plus: run dry-runs, apply, confirm and roll back changes; create, edit and delete groups; start a NetBox sync; see the names of stored credentials |
| `admin` | Everything an operator can, plus: manage local users; add, edit and delete device credentials; add local devices and assign credentials to devices; create and edit floor plans; set rack positions |

The full list of API endpoints and the role each needs is in
[Appendix C](#appendix-c-api-endpoints-by-role).

## Conventions
<!-- index: conventions -->

- `SWITCHYARD_…` names are settings. Section [Settings
  reference](#settings-reference) lists them all.
- Commands that start with `sudo` are for the .deb or .rpm install. Docker
  Compose equivalents are given where they differ.
- *Switchyard host* means the server or VM that runs Switchyard.

# Planning an install

## Requirements
<!-- index: requirements; PostgreSQL!version; operating systems -->

| Item | Requirement |
| --- | --- |
| Operating system | x86_64 / amd64 Linux with systemd: Debian 12+, Ubuntu 22.04+, RHEL / Rocky / Alma 8+, Fedora. Or any host with Docker Compose |
| Database | PostgreSQL 13 or newer, on the same host or elsewhere |
| CPU and memory | 2 vCPU and 4 GB RAM is plenty for hundreds of devices. Changes work on 5 devices at a time by default |
| Disk | A few GB. The database grows with the audit log and the configs saved before each change |
| Browser | A current Chrome, Edge, Firefox or Safari |

The packages bundle Python, the backend, the GUI and Caddy under
`/opt/switchyard`, so the system Python is not touched.

## Network access
<!-- index: ports; firewall; network access -->

Switchyard needs these connections. Open them in host and network firewalls
before you install.

| From | To | Port | Why |
| --- | --- | --- | --- |
| Users' browsers | Switchyard host | TCP 443 (and 80, which redirects) | GUI and API |
| Prometheus | Switchyard host | TCP 443 | `/metrics` |
| Switchyard host | Domain controllers | TCP 636 (LDAPS) or 389 | AD / LDAP sign-in |
| Switchyard host | NetBox | TCP 443 | Inventory sync |
| Switchyard host | IOS, NX-OS, EXOS devices | TCP 22 (SSH) | Changes |
| Switchyard host | Junos devices | TCP 830 (NETCONF) | Changes |
| Switchyard host | TNSR devices | TCP 443 (RESTCONF) | Changes |
| Switchyard host | ACME CA | TCP 443 | Only in `acme` TLS mode |

A device can use a non-standard port. Set it per device (see [Local
devices](#local-devices)).

## Decisions to make first
<!-- index: planning -->

Before you install, decide:

1. **The host name** users will browse to, for example
   `switchyard.corp.example.com`. It goes in `SWITCHYARD_HOSTNAME` and must be
   on the certificate.
2. **Where the certificate comes from.** See [HTTPS and
   certificates](#https-and-certificates).
3. **How people sign in.** Local accounts only, or AD / LDAP with three
   directory groups for the three roles.
4. **Whether to use NetBox.** You need its URL and a read-only API token.
5. **Who keeps the credential key.** Device credentials are encrypted with
   `SWITCHYARD_CREDENTIAL_KEY`. Losing it means re-entering every credential.
   Decide where its backup lives (a password vault, for example).

# Installing

## From the .deb or .rpm package
<!-- index: install!package; .deb package; .rpm package; SHA256SUMS -->

Download the package and `SHA256SUMS` from the [GitHub
release](https://github.com/nc-intezra/switchyard/releases), check the
download, and install it:

```sh
sha256sum -c --ignore-missing SHA256SUMS
sudo apt install ./switchyard_1.1.1-1_amd64.deb      # Debian, Ubuntu
sudo dnf install ./switchyard-1.1.1-1.x86_64.rpm     # RHEL, Rocky, Alma, Fedora
```

The install:

- creates a `switchyard` system user and group,
- creates `/var/lib/switchyard`, which holds Caddy's certificates,
- creates `/etc/switchyard/switchyard.env` for settings, readable only by root
  and the `switchyard` group,
- generates `SWITCHYARD_SECRET_KEY` (signs sign-in sessions) and
  `SWITCHYARD_CREDENTIAL_KEY` (encrypts device credentials) in that file.

A new install is not started until you set up the database.

**Copy `SWITCHYARD_CREDENTIAL_KEY` to your backup location now.**

### Files and services
<!-- index: file locations; systemd units; switchyard.target -->

| Path or unit | What it is |
| --- | --- |
| `/opt/switchyard` | Bundled Python, backend, GUI and Caddy |
| `/etc/switchyard/switchyard.env` | Settings |
| `/etc/switchyard/certs/` | Certificate and key for TLS mode `files` |
| `/var/lib/switchyard/` | Caddy's local CA and issued certificates |
| `switchyard-api.service` | The API. Applies database migrations each time it starts |
| `switchyard-web.service` | Caddy, on ports 80 and 443 |
| `switchyard.target` | Starts and stops both |
| `/usr/bin/switchyard` | The admin command (see [Appendix A](#appendix-a-command-reference)) |

### Set up the database
<!-- index: PostgreSQL!setup; database!create -->

On the Switchyard host, or on your own database server:

```sh
sudo -u postgres createuser --pwprompt switchyard
sudo -u postgres createdb --owner switchyard switchyard
```

On RHEL-family systems, run `sudo postgresql-setup --initdb` and start
`postgresql` first, and make sure `pg_hba.conf` allows password
(`scram-sha-256`) logins from localhost.

### Configure and start

Edit the settings file:

```sh
sudoedit /etc/switchyard/switchyard.env
```

At a minimum set:

- the password in `SWITCHYARD_DATABASE_URL`,
- `SWITCHYARD_HOSTNAME`,
- `SWITCHYARD_TLS_MODE` (and its files or ACME settings),
- `SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME` and `SWITCHYARD_BOOTSTRAP_ADMIN_PASSWORD`.

Then start Switchyard and check it:

```sh
sudo systemctl enable --now switchyard.target
systemctl status switchyard-api switchyard-web
curl -k https://localhost/api/health
sudo switchyard check
```

`switchyard check` tests the settings, the database connection, the
migrations, whether anyone can sign in and whether the API answers. It marks
each problem `FAIL` and says how to fix it.

`/api/health` returns `{"status": "ok", "version": "1.1.1"}`. Open
`https://<SWITCHYARD_HOSTNAME>` and sign in with the bootstrap admin.

## With Docker Compose
<!-- index: install!Docker Compose; Docker Compose -->

From a checkout of the repository at the release tag:

```sh
git clone --branch v1.1.1 https://github.com/nc-intezra/switchyard
cd switchyard
cp .env.example .env
```

Edit `.env`. Set at least `SWITCHYARD_DB_PASSWORD`, `SWITCHYARD_SECRET_KEY`,
`SWITCHYARD_CREDENTIAL_KEY`, `SWITCHYARD_HOSTNAME` and the bootstrap admin.
Generate the two keys like this:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(48))"      # secret key
docker compose run --rm api python -m switchyard.cli generate-key  # credential key
```

Then start it:

```sh
docker compose up -d --build
```

Compose runs three containers: `db` (PostgreSQL 16), `api` and `web`. Data
lives in three volumes:

| Volume | Holds | Back it up? |
| --- | --- | --- |
| `pgdata` | The database | Yes |
| `caddy_data` | Caddy's local CA and certificates | Yes, in `internal` and `acme` modes |
| `caddy_config` | Caddy's runtime config | No |

## First sign-in checklist
<!-- index: first sign-in; bootstrap admin -->

1. Sign in as the bootstrap admin.
2. Create a personal admin account for each administrator (see [Local
   accounts](#local-accounts)), or set up AD / LDAP.
3. Check the **External services** tab shows NetBox as connected, if you use it.
4. Add device credentials on the **Credentials** tab.
5. Create floor plans on the **Map** tab.
6. Remove `SWITCHYARD_BOOTSTRAP_ADMIN_PASSWORD` from the settings file. The
   account stays; the variable is only used when no local admin exists.

# Settings reference
<!-- index: settings; environment variables; switchyard.env; .env file -->

Switchyard reads its settings from environment variables. The packages load
them from `/etc/switchyard/switchyard.env`; Docker Compose loads `.env`.
Restart after any change:

```sh
sudo systemctl restart switchyard.target    # or: docker compose up -d
```

## Core settings
<!-- index: SWITCHYARD_DATABASE_URL; SWITCHYARD_SECRET_KEY; SWITCHYARD_TOKEN_TTL_MINUTES; session length -->

| Setting | Default | Meaning |
| --- | --- | --- |
| `SWITCHYARD_DATABASE_URL` | `postgresql+psycopg://switchyard:switchyard@localhost:5432/switchyard` | Database connection. Docker Compose builds it from `SWITCHYARD_DB_PASSWORD` |
| `SWITCHYARD_SECRET_KEY` | `change-me` | Signs sign-in tokens. Set a long random value. Changing it signs everyone out |
| `SWITCHYARD_TOKEN_TTL_MINUTES` | `60` | How long a sign-in lasts before the user must sign in again |
| `SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME` | none | First local admin, created at start-up if no local admin exists |
| `SWITCHYARD_BOOTSTRAP_ADMIN_PASSWORD` | none | Its password, at least 12 characters |
| `SWITCHYARD_CORS_ORIGINS` | `["http://localhost:5173"]` | Only needed for frontend development |

## Directory (AD / LDAP) settings

See [Active Directory and LDAP](#active-directory-and-ldap) for how they work.

| Setting | Default | Meaning |
| --- | --- | --- |
| `SWITCHYARD_LDAP_ENABLED` | `false` | Turn directory sign-in on |
| `SWITCHYARD_LDAP_URI` | `ldaps://dc.example.com` | Directory server |
| `SWITCHYARD_LDAP_BIND_DN` | empty | Service account Switchyard searches with |
| `SWITCHYARD_LDAP_BIND_PASSWORD` | empty | Its password |
| `SWITCHYARD_LDAP_USER_BASE_DN` | empty | Where to search for users |
| `SWITCHYARD_LDAP_USER_FILTER` | `(&(objectClass=user)(sAMAccountName={username}))` | How to find a user. `{username}` is what they typed |
| `SWITCHYARD_LDAP_GROUP_VIEWER` | empty | Group DN for the viewer role |
| `SWITCHYARD_LDAP_GROUP_OPERATOR` | empty | Group DN for the operator role |
| `SWITCHYARD_LDAP_GROUP_ADMIN` | empty | Group DN for the admin role |
| `SWITCHYARD_LDAP_TIMEOUT_SECONDS` | `5` | How long to wait for the directory |

## NetBox settings

See [NetBox](#netbox).

| Setting | Default | Meaning |
| --- | --- | --- |
| `SWITCHYARD_NETBOX_URL` | none | NetBox base URL. Leave unset to turn the sync off |
| `SWITCHYARD_NETBOX_TOKEN` | none | NetBox API token. Read-only is enough |
| `SWITCHYARD_NETBOX_VERIFY_TLS` | `true` | `true`, `false`, or a CA bundle path |
| `SWITCHYARD_NETBOX_SYNC_INTERVAL_MINUTES` | `15` | Sync on start and then every N minutes. `0` means manual only |
| `SWITCHYARD_NETBOX_STATUSES` | `["active","staged","planned"]` | NetBox device statuses to import |
| `SWITCHYARD_NETBOX_PLATFORM_MAP` | `{}` | Extra NetBox platform slug to Switchyard platform mappings |

## Device and change settings
<!-- index: SWITCHYARD_CHANGE_CONCURRENCY; SWITCHYARD_DEVICE_TIMEOUT_SECONDS; SWITCHYARD_DEVICE_VERIFY_TLS; SWITCHYARD_CREDENTIAL_KEY -->

| Setting | Default | Meaning |
| --- | --- | --- |
| `SWITCHYARD_CREDENTIAL_KEY` | none | Fernet key(s) that encrypt device credentials and saved configs. Comma-separated, newest first |
| `SWITCHYARD_DEVICE_TIMEOUT_SECONDS` | `60` | How long to wait for a device to connect or answer |
| `SWITCHYARD_DEVICE_VERIFY_TLS` | `true` | TLS checks for TNSR RESTCONF: `true`, `false` or a CA bundle path |
| `SWITCHYARD_CHANGE_CONCURRENCY` | `5` | How many devices a dry-run, apply or rollback works on at once |

## GUI and TLS settings

See [HTTPS and certificates](#https-and-certificates).

| Setting | Default | Meaning |
| --- | --- | --- |
| `SWITCHYARD_HOSTNAME` | `localhost` | The name users browse to. Must match the certificate |
| `SWITCHYARD_TLS_MODE` | `internal` | `internal`, `acme`, `files` or `off` |
| `SWITCHYARD_ACME_CA` | empty | ACME directory URL. Empty means Let's Encrypt |
| `SWITCHYARD_ACME_EMAIL` | empty | Contact address sent to the ACME CA |
| `SWITCHYARD_ACME_CA_ROOT` | empty | Root certificate of a private ACME CA |
| `SWITCHYARD_HTTP_PORT` | `80` | Docker Compose only: host port for HTTP |
| `SWITCHYARD_HTTPS_PORT` | `443` | Docker Compose only: host port for HTTPS |

# HTTPS and certificates
<!-- index: TLS; HTTPS; certificates; Caddy; SWITCHYARD_TLS_MODE -->

Caddy serves the GUI and API over HTTPS. Pick where its certificate comes from
with `SWITCHYARD_TLS_MODE`. In every mode except `off`, HTTP on port 80
redirects to HTTPS. The mode is checked when `switchyard-web` starts, so a
missing certificate stops it with an error instead of serving the wrong one.

| Mode | Certificate comes from | You provide |
| --- | --- | --- |
| `internal` (default) | Caddy's own local CA | Nothing. Hand out the CA root so browsers trust it |
| `acme` | An ACME CA: Let's Encrypt, or an enterprise one such as step-ca, AD CS with an ACME gateway, or Vault PKI | `SWITCHYARD_ACME_CA`, optionally `SWITCHYARD_ACME_EMAIL` and `SWITCHYARD_ACME_CA_ROOT` |
| `files` | Your enterprise CA, issued by hand | `tls.crt` (cert plus intermediates) and `tls.key` |
| `off` | Nobody: plain HTTP on port 80 | TLS at a proxy in front of Switchyard |

## internal mode
<!-- index: TLS!internal mode; CA root; root certificate -->

Caddy creates its own certificate authority and issues and renews the
certificate itself. Browsers will warn until they trust the CA root. Copy the
root and distribute it, for example with a Group Policy:

```sh
sudo cp /var/lib/switchyard/web/caddy/pki/authorities/local/root.crt switchyard-root.crt
# Docker Compose:
docker compose cp web:/data/caddy/pki/authorities/local/root.crt switchyard-root.crt
```

Back up `/var/lib/switchyard` (or the `caddy_data` volume). If it is lost,
Caddy creates a new CA and every client needs the new root.

## acme mode
<!-- index: TLS!ACME mode; ACME; Let's Encrypt; step-ca; AD CS -->

Caddy requests and renews the certificate over ACME.

- For Let's Encrypt, leave `SWITCHYARD_ACME_CA` empty. The host name must be
  public and port 80 or 443 reachable from the internet.
- For an enterprise ACME CA, set `SWITCHYARD_ACME_CA` to its directory URL. If
  its root is not publicly trusted, place the root in `/etc/switchyard/certs`
  (or `./certs` for Docker) and set `SWITCHYARD_ACME_CA_ROOT` to its path.

## files mode
<!-- index: TLS!files mode; enterprise CA; CSR -->

Put the certificate your enterprise CA issued, followed by its intermediates,
in `tls.crt`, and the unencrypted key in `tls.key`:

| Install type | Folder |
| --- | --- |
| Package | `/etc/switchyard/certs/`, readable by the `switchyard` group |
| Docker Compose | `./certs/` in the checkout |

For an AD CS (Microsoft) CA:

```sh
openssl req -new -newkey rsa:2048 -nodes \
  -keyout tls.key -out switchyard.csr \
  -subj "/CN=switchyard.corp.example.com" \
  -addext "subjectAltName=DNS:switchyard.corp.example.com"
# Submit switchyard.csr with the Web Server template, download the
# certificate as Base 64 with the chain, then:
cat switchyard.cer intermediate.cer > tls.crt
chmod 640 tls.key
```

After replacing the files, restart or reload:

```sh
sudo systemctl restart switchyard-web
docker compose exec web caddy reload --config /etc/caddy/Caddyfile
```

Set a reminder before the certificate expires: Switchyard does not renew
`files` certificates.

## off mode
<!-- index: TLS!off mode; reverse proxy -->

Caddy serves plain HTTP on port 80. Use it only when another proxy or load
balancer in front of Switchyard terminates TLS, and keep port 80 reachable
only from that proxy.

# Sign-in and accounts
<!-- index: sign-in; authentication; accounts -->

People sign in with a local account, a directory account, or both. Sign-in
returns a token that lasts `SWITCHYARD_TOKEN_TTL_MINUTES` (60 by default). The
GUI keeps it for the browser tab only, so closing the tab signs the user out.

Every sign-in, successful or not, is in the audit log as `auth.login`, with the
source (`local` or `ldap`) and, for a failure, the reason.

## The bootstrap admin
<!-- index: bootstrap admin; SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME -->

When Switchyard starts and finds no active local admin, it creates one from
`SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME` and `SWITCHYARD_BOOTSTRAP_ADMIN_PASSWORD`.
Keep this account as the break-glass login: local accounts are checked before
the directory, so it works even when the domain controllers are down.

## Local accounts
<!-- index: local accounts; users!create; users!deactivate; passwords!local -->

In 1.1.1 local accounts are managed through the API; there is no Users page in
the GUI yet. Use the interactive API docs at `https://<host>/api/docs`
(click **Authorize** and sign in), or `curl`:

```sh
HOST=https://switchyard.corp.example.com
TOKEN=$(curl -s $HOST/api/auth/login \
  -d username=admin -d password='…' | jq -r .access_token)

# List users
curl -s -H "Authorization: Bearer $TOKEN" $HOST/api/users

# Create a user
curl -s -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  $HOST/api/users -d '{"username": "jdoe", "password": "a-long-passphrase",
  "display_name": "Jo Doe", "email": "jdoe@example.com", "role": "operator"}'

# Change a role, reset a password, or deactivate (user id 7)
curl -s -X PATCH -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  $HOST/api/users/7 -d '{"is_active": false}'
```

Rules:

- User names may use letters, digits and `. _ @ -`. They are stored in lower
  case.
- Passwords are at least 12 characters and are stored as argon2 hashes.
- Users are deactivated, not deleted, so the audit log keeps pointing at them.
- Every create and update is in the audit log as `user.create` or
  `user.update`.

## Active Directory and LDAP
<!-- index: LDAP; Active Directory; AD groups; directory groups; memberOf; role mapping -->

With `SWITCHYARD_LDAP_ENABLED=true`, Switchyard signs a directory user in like
this:

1. It binds as the service account (`SWITCHYARD_LDAP_BIND_DN`).
2. It searches `SWITCHYARD_LDAP_USER_BASE_DN` with `SWITCHYARD_LDAP_USER_FILTER`,
   replacing `{username}` with what the user typed.
3. It binds as the user found, to check the password. The password is never
   stored.
4. It reads the user's `memberOf` and picks the highest role whose group DN
   matches: admin, then operator, then viewer.

A user in none of the three groups cannot sign in. Group DNs are compared
without regard to case. Only groups listed directly in `memberOf` count: if
you use nested groups, make the role groups' members the users themselves or
list the nested group's DN.

The first time a directory user signs in, Switchyard adds a shadow account so
the audit log can refer to them. The directory stays in charge: their role,
name and email are refreshed from it at every sign-in. To take access away,
remove them from the groups. An admin can also deactivate the shadow account
through the API.

Order and fallback:

- Local accounts are tried first. A local account wins over a directory account
  with the same name.
- If the directory can't be reached, sign-in fails with *Directory unavailable,
  try again later* (HTTP 503) and the audit log records reason
  `directory_unavailable`. Local accounts still work.

A sample configuration:

```ini
SWITCHYARD_LDAP_ENABLED=true
SWITCHYARD_LDAP_URI=ldaps://dc01.corp.example.com
SWITCHYARD_LDAP_BIND_DN=CN=svc-switchyard,OU=Service Accounts,DC=corp,DC=example,DC=com
SWITCHYARD_LDAP_BIND_PASSWORD=…
SWITCHYARD_LDAP_USER_BASE_DN=OU=People,DC=corp,DC=example,DC=com
SWITCHYARD_LDAP_GROUP_VIEWER=CN=Switchyard Viewers,OU=Groups,DC=corp,DC=example,DC=com
SWITCHYARD_LDAP_GROUP_OPERATOR=CN=Switchyard Operators,OU=Groups,DC=corp,DC=example,DC=com
SWITCHYARD_LDAP_GROUP_ADMIN=CN=Switchyard Admins,OU=Groups,DC=corp,DC=example,DC=com
```

The service account needs only read access to users and their `memberOf`.

# NetBox
<!-- index: NetBox; source of truth; inventory!NetBox; External services tab -->

NetBox is Switchyard's source of truth for sites, locations, racks and
devices. Switchyard keeps a read-only copy and never writes to NetBox. Device
credentials are never stored in NetBox.

## Turning the sync on
<!-- index: NetBox!token; NetBox!sync schedule; SWITCHYARD_NETBOX_URL; SWITCHYARD_NETBOX_TOKEN -->

1. In NetBox, create an API token for a service user. Read-only is enough.
2. Set `SWITCHYARD_NETBOX_URL` and `SWITCHYARD_NETBOX_TOKEN`.
3. If NetBox's certificate is from your enterprise CA, set
   `SWITCHYARD_NETBOX_VERIFY_TLS` to the CA bundle's path.
4. Restart Switchyard.

Switchyard syncs at start-up, then every
`SWITCHYARD_NETBOX_SYNC_INTERVAL_MINUTES` minutes. Operators and admins can
also press **Sync now** on the **External services** tab, which shows the
schedule, the last sync and the recent sync history. Each sync is in the audit
log as `inventory.sync`.

## What is imported
<!-- index: NetBox!what is imported; NetBox!statuses; removed devices -->

- Sites, locations, racks (with facility ID and height) and devices.
- For each device: name, primary IP, platform, role, tags, tenant, site, rack
  and position, and status.
- Only devices whose NetBox status is in `SWITCHYARD_NETBOX_STATUSES`.

A device deleted from NetBox, or moved to a status that isn't imported, is
hidden in Switchyard but kept, so old changes and audit entries still show it.
It reappears if it comes back.

On a NetBox device, only the port and the credential can be set in Switchyard.
Everything else is changed in NetBox.

## Platform mapping
<!-- index: platform mapping; SWITCHYARD_NETBOX_PLATFORM_MAP; unsupported platforms -->

Switchyard matches each NetBox platform's slug to one of its own platforms.
These slugs are built in:

| Switchyard platform | NetBox slugs |
| --- | --- |
| `cisco_ios` | `ios`, `cisco-ios`, `ios-xe`, `iosxe`, `cisco-ios-xe`, `cisco-iosxe` |
| `cisco_nxos` | `nxos`, `nx-os`, `cisco-nxos`, `cisco-nx-os` |
| `juniper_junos` | `junos`, `juniper-junos`, `juniper` |
| `extreme_exos` | `exos`, `extreme-exos`, `extremexos`, `switch-engine` |
| `netgate_tnsr` | `tnsr`, `netgate-tnsr` |
| `unifi_os` | `unifi`, `unifi-os`, `ubiquiti-unifi` (listed, but no driver in 1.1.1) |

Slugs that don't match show under **Unsupported platforms** on the External
services tab, and those devices can't be picked for a change. If one is really
a supported platform, add it:

```ini
SWITCHYARD_NETBOX_PLATFORM_MAP={"c9300-iosxe": "cisco_ios", "qfx": "juniper_junos"}
```

# Device credentials
<!-- index: credentials; device credentials; encryption; Fernet -->

Switchyard signs in to each device with a stored credential: a user name, a
password and, for Cisco, an optional enable secret. One credential can be used
by many devices.

## How they are protected
<!-- index: credential key; SWITCHYARD_CREDENTIAL_KEY; encryption!credentials -->

- Passwords and enable secrets are encrypted in the database with
  authenticated encryption (Fernet), using `SWITCHYARD_CREDENTIAL_KEY`. The key
  lives in the settings file, not in the database.
- The API accepts them but never returns them. The GUI only shows whether a
  password or enable secret is set.
- The running config saved before each change, used for rollback, is encrypted
  with the same key.
- Every create, update and delete is in the audit log as
  `credential.create`, `credential.update` or `credential.delete`, without the
  secret.

If the key is missing or wrong, dry-runs and applies fail with an error that
names `SWITCHYARD_CREDENTIAL_KEY`, and new credentials can't be saved.

## Adding and assigning credentials
<!-- index: credentials!add; credentials!assign; enable secret -->

1. Open the **Credentials** tab and fill in **New credential**: a name, the
   user name, the password and, if needed, the enable secret. Click **Save
   credential**.
2. On the **Devices** tab, pick the credential in each device's
   **Credential** column. Devices without one show *No credential* and fail
   their dry-run.

To change a password, update the credential with `PATCH
/api/credentials/{id}` (the GUI only adds and deletes them in 1.1.1); every
device that uses it picks up the new one. A credential still assigned to
devices can't be deleted: the error lists the devices to move to another
credential first.

Use an account on the devices with the least privilege that can read and
change config. On Junos, NETCONF must be enabled
(`set system services netconf ssh`). On TNSR, RESTCONF must be enabled.

## Backing up and rotating the key
<!-- index: key rotation; rotate-credentials; generate-key; backup!credential key -->

Back up `SWITCHYARD_CREDENTIAL_KEY` with the database. A database backup
without the key cannot decrypt credentials or saved configs.

To rotate the key:

1. Generate a new one:
   ```sh
   switchyard generate-key
   ```
2. Put it first in the setting, followed by the old key:
   `SWITCHYARD_CREDENTIAL_KEY=NEWKEY,OLDKEY`
3. Restart, then re-encrypt everything with the new key:
   ```sh
   sudo systemctl restart switchyard.target
   sudo switchyard rotate-credentials
   ```
4. Once it reports `Re-encrypted N credential(s)`, remove the old key and
   restart again.

If any value can't be decrypted, `rotate-credentials` changes nothing and says
which credential failed.

On Docker Compose, run the commands in the `api` container:
`docker compose exec api python -m switchyard.cli rotate-credentials`.

# Inventory and the datacenter map

## Local devices
<!-- index: local devices; devices!add; port!device -->

Devices that aren't in NetBox yet can be added by an admin. On the **Devices**
tab, click **Add local device** and enter the name, host or IP, platform and,
optionally, port, role, site, tags and credential. Local devices are marked
*local* in the device list. Move them into NetBox when you can, so groups and
the map pick them up properly.

Admins can edit or delete local devices through the API. NetBox devices can
only have their port and credential changed here. Each change is in the audit
log as `device.create`, `device.update` or `device.delete`.

## Floor plans
<!-- index: floor plans; TIA-606-C; map!floor plans; grid -->

The **Map** tab draws each room as a TIA-606-C grid. A floor plan is one room
(a *floor space*) at one site. Rack positions use the TIA-606-C form
`fs.XXYY`, for example `1A.AJ05`: floor space `1A`, column `AJ`, row `05`.
Columns are one or two letters, rows two digits.

To add a plan, click **New floor plan** and fill in:

| Field | Meaning |
| --- | --- |
| Site | The NetBox site the room is in. Can't be changed later |
| Room name | A label, for example *Hall A* |
| Floor space (TIA-606-C) | The floor and room, for example `1A`. Can't be changed later |
| NetBox location | Optional. Racks whose facility ID has no floor space are placed on the plan whose location matches theirs |
| First column, Columns | The first column letter and how many columns |
| First row, Rows | The first row number and how many rows |

Under **Mark cells**, pick a kind and click cells to mark what isn't a rack
position: cold aisle, hot aisle, cooling unit, power, wall or column, door, or
reserved. **Clear** removes a mark. Click **Create plan** (or **Save plan**).
To change a plan later, pick it and click **Edit plan**; the edit form also
deletes it. Each change is in the audit log as `floor_plan.create`,
`floor_plan.update` or `floor_plan.delete`.

## Rack positions
<!-- index: rack positions; facility ID; unplaced racks; rack.position -->

A rack is placed from its NetBox **facility ID** when that is a TIA-606-C ID,
which keeps NetBox the source of truth. Otherwise an admin can set its
position in Switchyard: click the rack (or find it under *Racks … not on a
map*), enter a position under **Position in Switchyard**, and click **Move
rack**. That position overrides NetBox and survives syncs. Clear the field and
click **Use NetBox facility ID** to go back. Each move is in the audit log as
`rack.position`.

Racks that can't be placed are listed under the map with the reason:

| Reason | Fix |
| --- | --- |
| Not a TIA-606-C ID | Set the facility ID in NetBox to `fs.XXYY`, or set a position in Switchyard |
| No plan for the room | Create a floor plan for that floor space at the rack's site |
| Outside the grid | Widen the plan, or correct the ID |
| On a marked cell | Clear the cell, or correct the ID |
| Cell already taken | Two racks claim one cell. Correct one of them |

# Monitoring and logs

## Health check
<!-- index: health check; /api/health -->

`GET /api/health` needs no sign-in and returns the status and version:

```json
{"status": "ok", "version": "1.1.1"}
```

Point your load balancer or uptime monitor at it.

## Prometheus metrics
<!-- index: Prometheus; /metrics; metrics -->

`/metrics` serves Prometheus metrics:

| Metric | Labels | Meaning |
| --- | --- | --- |
| `switchyard_http_requests_total` | `method`, `route`, `status` | API requests |
| `switchyard_http_request_duration_seconds` | `method`, `route` | API latency histogram |
| `switchyard_logins_total` | `source`, `outcome` | Sign-ins by `local` or `ldap`, success or failure |

A useful alert is a jump in `switchyard_logins_total{outcome="failure"}`.

## Metrics API tokens
<!-- index: /metrics!tokens; metrics tokens; API token; Prometheus!scrape config; Your account dialog -->

`/metrics` needs a per-user API token, sent as `Authorization: Bearer <token>`.
A request without a valid token gets `401`. A sign-in session token does not
open `/metrics`, and a metrics token opens nothing else.

To set up Prometheus:

1. Create a dedicated local `viewer` account for Prometheus (see [Local
   accounts](#local-accounts)) and sign in as it. Any role can hold a token,
   but a low-privilege account limits the damage if the token leaks.
2. Click the user name in the top bar. In the **Your account** dialog, under
   **Metrics API token**, click **Generate token**.
3. Copy the token from the green box. It is shown only once; Switchyard keeps
   only a SHA-256 hash of it.
4. Save it where Prometheus can read it, for example
   `/etc/prometheus/switchyard.token`, mode `0400`, owned by the Prometheus
   user.
5. Add a scrape job. The dialog's **Prometheus scrape config** section has one
   ready to copy:

```yaml
scrape_configs:
  - job_name: switchyard
    scheme: https
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/switchyard.token
    static_configs:
      - targets: ["switchyard.corp.example.com"]
    # In the internal TLS mode, trust Caddy's root:
    # tls_config:
    #   ca_file: /etc/prometheus/switchyard-root.crt
```

Check it by hand:

```sh
curl -H "Authorization: Bearer $(cat switchyard.token)" https://switchyard.corp.example.com/metrics
```

![Generating a token](../../screenshots/metrics-tokens/2-token-generated.png)

How tokens behave:

- Each user has at most one token: `sy_` followed by 256 random bits. The
  dialog shows its first characters, when it was created and when it was last
  used.
- **Regenerate** replaces it, and the old token stops working at once.
  **Revoke** removes it. Both ask for confirmation.
- A token stops working when its user is deactivated.
- An admin can revoke anyone's token: `DELETE /api/users/{id}/api-token`.
- Creating, regenerating and revoking are in the audit log as
  `api_token.create`, `api_token.regenerate` and `api_token.revoke`, with the
  token's prefix only.

Users can also manage their own token through the API with `GET`, `POST` and
`DELETE /api/auth/me/api-token`, using their sign-in token. `POST` returns the
new token once.

**Upgrading from 1.0.0:** `/metrics` used to be open. After upgrading, existing
scrapers get `401` until they are given a token.

## Logs
<!-- index: logs; journalctl -->

```sh
journalctl -u switchyard-api -u switchyard-web      # package install
docker compose logs api web                         # Docker Compose
```

The API logs each request, NetBox syncs, and device errors. The audit log
(the **Audit log** tab, or `GET /api/audit`) is the record of who did what;
see [Appendix B](#appendix-b-audit-actions).

# Backup, upgrade and removal

## What to back up
<!-- index: backup; restore; pg_dump -->

| What | Why |
| --- | --- |
| The PostgreSQL database | Users, audit log, inventory, changes, saved configs, credentials (encrypted) |
| `SWITCHYARD_CREDENTIAL_KEY` | Without it, the credentials and saved configs in the database can't be read |
| `/etc/switchyard/switchyard.env` (or `.env`) | All other settings |
| `/var/lib/switchyard` (or `caddy_data`) | The local CA in `internal` mode |
| `/etc/switchyard/certs` (or `./certs`) | Certificate and key in `files` mode |

A nightly database dump:

```sh
sudo -u postgres pg_dump -Fc switchyard > switchyard-$(date +%F).dump
```

To restore, stop Switchyard, restore the dump into an empty database with
`pg_restore`, put the settings file (with the same credential key) back, and
start Switchyard.

## Upgrading
<!-- index: upgrade; migrations -->

Read the release notes, back up, then install the newer package the same way
as the first. Running services restart, and the settings file is kept.
`switchyard-api` applies any database migrations as it starts. To run them by
hand: `sudo switchyard migrate`.

On Docker Compose, check out the new tag and run `docker compose up -d
--build`.

Don't upgrade while a change is running or waiting for its commit-confirm. A
change interrupted by a restart is marked failed and logged as
`change.interrupted`.

## Removing
<!-- index: uninstall; remove -->

```sh
sudo apt remove switchyard      # or: sudo dnf remove switchyard
```

This stops and removes the services but keeps `/etc/switchyard`,
`/var/lib/switchyard` and the database, so a reinstall picks up where it left
off. Delete them by hand to remove everything.

# Security checklist
<!-- index: security; hardening -->

- [ ] `SWITCHYARD_SECRET_KEY` is a long random value, not `change-me`.
- [ ] `SWITCHYARD_CREDENTIAL_KEY` is set and backed up somewhere other than the
      database backup.
- [ ] TLS is on (`internal`, `acme` or `files`), or `off` only behind a TLS
      proxy that alone can reach port 80.
- [ ] The bootstrap password has been removed from the settings file, and each
      admin has a personal account.
- [ ] Directory sign-in uses `ldaps://`, and the service account is read-only.
- [ ] The NetBox token is read-only.
- [ ] Device accounts in credentials have only the rights they need.
- [ ] Prometheus scrapes `/metrics` with a token from a dedicated `viewer`
      account, stored in a file only Prometheus can read.
- [ ] The settings file is mode `0640`, owned by `root:switchyard`.
- [ ] Database backups are taken and a restore has been tested.

# Troubleshooting
<!-- index: troubleshooting -->

| Symptom | Likely cause and fix |
| --- | --- |
| Sign-in says *the Switchyard API isn't running* | `switchyard-web` is up but `switchyard-api` isn't. Run `sudo switchyard check` |
| `switchyard-api` won't start | Run `sudo switchyard check` and `journalctl -u switchyard-api`. Usually the database user or database doesn't exist yet, the password in `SWITCHYARD_DATABASE_URL` is wrong or still `CHANGE-ME`, or PostgreSQL isn't running. Percent-encode `@ : / % #` in the password |
| Nobody can sign in on a new install | No admin exists yet. Set `SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME` and `_PASSWORD` and restart `switchyard-api` |
| `switchyard-web` won't start | In `files` mode, `tls.crt` or `tls.key` is missing or unreadable by the `switchyard` group |
| Prometheus gets `401` from `/metrics` | No token, a revoked or regenerated token, or its user is deactivated. Generate a new one |
| Browser warns about the certificate | In `internal` mode, the CA root isn't trusted yet. Otherwise `SWITCHYARD_HOSTNAME` doesn't match the name in the browser |
| Nobody from AD can sign in | Check the audit log reason for `auth.login`. `directory_unavailable`: Switchyard can't reach or bind to the DC. Otherwise check the base DN, filter and group DNs |
| One AD user can't sign in | They aren't directly in one of the three role groups |
| External services says *last sync failed* | Open the sync history for the error. Usually the token, URL or TLS verification |
| Devices show *Unsupported platform* | Add their NetBox slug to `SWITCHYARD_NETBOX_PLATFORM_MAP` |
| Dry-run fails with *no credential is assigned* | Assign a credential on the Devices tab |
| Dry-run fails mentioning `SWITCHYARD_CREDENTIAL_KEY` | The key is missing, mistyped or not the one the credentials were saved with |
| Dry-run times out | Firewall between Switchyard and the device, wrong port, or raise `SWITCHYARD_DEVICE_TIMEOUT_SECONDS` |
| A rack isn't on the map | See the reason in the list under the map, and [Rack positions](#rack-positions) |

# Appendix A: Command reference
<!-- index: switchyard command; CLI -->

The packages install a `switchyard` command. It reads
`/etc/switchyard/switchyard.env`.

| Command | What it does |
| --- | --- |
| `switchyard version` | Print the installed version |
| `sudo switchyard check` | Check the settings, database, migrations, admin accounts and API, and say how to fix what's wrong |
| `sudo switchyard migrate` | Apply database migrations |
| `switchyard generate-key` | Print a new credential key |
| `sudo switchyard rotate-credentials` | Re-encrypt all credentials with the first key in `SWITCHYARD_CREDENTIAL_KEY` |

On Docker Compose, run `docker compose exec api python -m switchyard.cli
<command>` for `generate-key` and `rotate-credentials`, and `docker compose
exec api alembic upgrade head` to migrate.

# Appendix B: Audit actions
<!-- index: audit log!actions; audit actions -->

The audit log is append-only: entries can't be edited or deleted through
Switchyard. Each entry has the time, the actor, the action, the target, the
outcome, the client address and a detail record.

| Action | Recorded when |
| --- | --- |
| `auth.login` | Someone signs in, or fails to |
| `user.create`, `user.update` | An admin creates or changes a local user |
| `credential.create`, `credential.update`, `credential.delete` | An admin changes a device credential |
| `device.create`, `device.update`, `device.delete` | A local device is added, changed or deleted, or a device's port or credential changes |
| `group.create`, `group.update`, `group.delete` | Someone changes a device group |
| `inventory.sync` | A NetBox sync runs, on schedule or on demand |
| `floor_plan.create`, `floor_plan.update`, `floor_plan.delete` | An admin changes a floor plan |
| `rack.position` | An admin sets or clears a rack's position |
| `api_token.create`, `api_token.regenerate`, `api_token.revoke` | A metrics API token is created, replaced or revoked |
| `change.create` | Someone saves a change |
| `change.dry_run` | A dry-run runs |
| `change.apply`, `change.apply.device` | A change is applied, overall and per device, with the diff applied |
| `change.confirm.device` | A commit-confirm change is kept on a device |
| `change.confirm_expired` | The commit-confirm timer ran out and the devices reverted |
| `change.rollback`, `change.rollback.device` | A change is rolled back, overall and per device |
| `change.interrupted` | A change was running when Switchyard restarted |
| `change.job_crashed` | A change job failed unexpectedly |

To export the log, page through `GET /api/audit?limit=500`, then
`?limit=500&before_id=<last id>`. Filter one action with `?action=change.apply`.

# Appendix C: API endpoints by role
<!-- index: API; OpenAPI; /api/docs; endpoints -->

The full, interactive reference is at `https://<host>/api/docs`, and the
OpenAPI spec at `/api/openapi.json`. Sign in with `POST /api/auth/login`
(form fields `username` and `password`) and send the token as
`Authorization: Bearer <token>`.

| Endpoint | Minimum role |
| --- | --- |
| `GET /api/health`, `POST /api/auth/login` | none |
| `GET /api/auth/me`, `GET`, `POST`, `DELETE /api/auth/me/api-token` | any signed-in user |
| `GET /metrics` | a metrics API token (`Authorization: Bearer sy_…`) |
| `GET /api/devices`, `/api/devices/{id}`, `/api/sites`, `/api/racks` | viewer |
| `GET /api/groups`, `/api/groups/{id}/devices`, `POST /api/groups/preview` | viewer |
| `GET /api/changes`, `/api/changes/{id}`, `/api/platforms` | viewer |
| `GET /api/floor-plans`, `/api/floor-plans/{id}/map`, `/api/racks/{id}/placement` | viewer |
| `GET /api/inventory/status`, `/api/inventory/syncs`, `/api/audit` | viewer |
| `POST /api/changes`, `POST /api/changes/{id}/dry-run`, `/apply`, `/confirm`, `/rollback` | operator |
| `POST`, `PATCH`, `DELETE /api/groups…` | operator |
| `POST /api/inventory/sync`, `GET /api/credentials` | operator |
| `GET`, `POST`, `PATCH /api/users…`, `DELETE /api/users/{id}/api-token` | admin |
| `POST`, `PATCH`, `DELETE /api/credentials…` | admin |
| `POST`, `PATCH`, `DELETE /api/devices…` | admin |
| `POST`, `PATCH`, `DELETE /api/floor-plans…`, `PUT /api/racks/{id}/position` | admin |
