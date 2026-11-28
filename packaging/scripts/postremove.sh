#!/bin/sh
# The database, /var/lib/switchyard and /etc/switchyard are kept on removal,
# so device credentials stay readable if Switchyard is reinstalled.
set -e
if [ -d /run/systemd/system ]; then
  systemctl daemon-reload >/dev/null 2>&1 || true
fi
exit 0
