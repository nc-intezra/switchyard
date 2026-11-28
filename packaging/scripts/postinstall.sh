#!/bin/sh
# Runs after install and upgrade, for both .deb and .rpm.
set -e

if ! getent group switchyard >/dev/null; then
  groupadd --system switchyard
fi
if ! getent passwd switchyard >/dev/null; then
  useradd --system --gid switchyard --home-dir /var/lib/switchyard --no-create-home \
    --shell /usr/sbin/nologin --comment "Switchyard" switchyard
fi

install -d -o switchyard -g switchyard -m 0750 /var/lib/switchyard /var/lib/switchyard/web

ENV_FILE=/etc/switchyard/switchyard.env
PY=/opt/switchyard/python/bin/python3
if grep -q '^SWITCHYARD_SECRET_KEY=@GENERATE@$' "$ENV_FILE"; then
  key=$("$PY" -c 'import secrets; print(secrets.token_urlsafe(48))')
  sed -i "s|^SWITCHYARD_SECRET_KEY=@GENERATE@\$|SWITCHYARD_SECRET_KEY=$key|" "$ENV_FILE"
fi
if grep -q '^SWITCHYARD_CREDENTIAL_KEY=@GENERATE@$' "$ENV_FILE"; then
  key=$("$PY" -m switchyard.cli generate-key)
  sed -i "s|^SWITCHYARD_CREDENTIAL_KEY=@GENERATE@\$|SWITCHYARD_CREDENTIAL_KEY=$key|" "$ENV_FILE"
fi
chown root:switchyard /etc/switchyard /etc/switchyard/certs "$ENV_FILE"
chmod 0750 /etc/switchyard /etc/switchyard/certs
chmod 0640 "$ENV_FILE"

if [ -d /run/systemd/system ]; then
  systemctl daemon-reload >/dev/null 2>&1 || true
  # On upgrade, restart what was running. A new install isn't started until
  # the database is set up; see /usr/share/doc/switchyard/README.md.
  systemctl try-restart switchyard-api.service switchyard-web.service >/dev/null 2>&1 || true
  if ! systemctl is-active --quiet switchyard-api.service; then
    cat <<'NEXT'

Switchyard is installed but not started. Next:
  1. Create the PostgreSQL user and database:
       sudo -u postgres createuser --pwprompt switchyard
       sudo -u postgres createdb --owner switchyard switchyard
  2. In /etc/switchyard/switchyard.env, put that password in
     SWITCHYARD_DATABASE_URL and set a first admin
     (SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME and _PASSWORD).
  3. sudo systemctl enable --now switchyard.target
  4. sudo switchyard check
Details: /usr/share/doc/switchyard/README.md
NEXT
  fi
fi
exit 0
