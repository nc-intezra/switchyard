# Installing Switchyard from a .deb or .rpm

The packages are for x86_64 / amd64 Linux with systemd: Debian 12+, Ubuntu
22.04+, RHEL / Rocky / Alma 8+ and Fedora. They are self-contained. Python, the
backend, the GUI and Caddy (for HTTPS) live under `/opt/switchyard`, so the
system Python isn't touched. PostgreSQL 13 or newer is needed and isn't bundled.

## Install

Download the package and `SHA256SUMS` from the GitHub release, check it, then:

```sh
sha256sum -c --ignore-missing SHA256SUMS
sudo apt install ./switchyard_1.0.0-1_amd64.deb        # Debian, Ubuntu
sudo dnf install ./switchyard-1.0.0-1.x86_64.rpm     # RHEL, Rocky, Alma, Fedora
```

The install creates a `switchyard` system user, `/var/lib/switchyard` for
Caddy's certificates and `/etc/switchyard/switchyard.env` for settings. It
generates the session signing key and the device credential key in that file.
**Back up the credential key**: without it, stored device credentials can't be
decrypted.

## Set up the database

On the same host (or point `SWITCHYARD_DATABASE_URL` at your own server):

```sh
sudo -u postgres createuser --pwprompt switchyard
sudo -u postgres createdb --owner switchyard switchyard
```

On RHEL-family systems, run `sudo postgresql-setup --initdb` and start
`postgresql` first, and make sure `pg_hba.conf` allows password (`scram-sha-256`)
logins from localhost.

## Configure and start

Edit `/etc/switchyard/switchyard.env`: set the database password in
`SWITCHYARD_DATABASE_URL`, the GUI's `SWITCHYARD_HOSTNAME`, the TLS mode, a
first admin, and LDAP and NetBox if you use them. Then:

```sh
sudo systemctl enable --now switchyard.target
```

`switchyard-api` applies database migrations each time it starts and listens
on 127.0.0.1:8000. `switchyard-web` serves the GUI on ports 80 and 443.

TLS modes are the same as the Docker install: `internal` (Caddy's own CA),
`acme`, `files` (put `tls.crt` with the full chain and `tls.key` in
`/etc/switchyard/certs`, readable by the `switchyard` group) or `off`.

## Admin commands

```sh
switchyard version
sudo switchyard migrate               # apply migrations by hand
switchyard generate-key               # new credential key, for rotation
sudo switchyard rotate-credentials    # re-encrypt with the newest key
```

Logs: `journalctl -u switchyard-api -u switchyard-web`.

## Upgrade and remove

Install a newer package the same way. Running services are restarted, and
`/etc/switchyard/switchyard.env` is kept. Removing the package stops the
services and keeps `/etc/switchyard`, `/var/lib/switchyard` and the database.

## Building the packages

`packaging/build.sh` builds both into `dist/`. It needs curl, Node.js 22 and
network access to GitHub and PyPI. CI runs it on every `v*` tag, installs each
package on a clean system, and attaches them to the GitHub release.
