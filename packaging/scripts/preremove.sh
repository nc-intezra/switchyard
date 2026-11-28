#!/bin/sh
# Runs before removal and before upgrade. Only stop the services on removal:
# deb passes "remove", rpm passes 0 when no version will be left.
set -e
case "${1:-}" in
  remove|0)
    if [ -d /run/systemd/system ]; then
      systemctl disable --now switchyard.target switchyard-api.service switchyard-web.service \
        >/dev/null 2>&1 || true
    fi
    ;;
esac
exit 0
