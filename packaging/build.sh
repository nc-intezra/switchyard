#!/bin/sh
# Builds the Switchyard .deb and .rpm packages into dist/.
#
#   packaging/build.sh            version from backend/switchyard/__init__.py
#
# The packages are self-contained: they carry their own Python (from
# python-build-standalone), the backend and its dependencies, the built GUI and
# a Caddy binary, all under /opt/switchyard. PostgreSQL is not bundled.
#
# Needs: curl, tar, node/npm, and network access to GitHub and PyPI.
# Only x86_64 / amd64 is built for now.
set -eu

PYTHON_VERSION=3.12.12
PYTHON_BUILD=20251014
CADDY_VERSION=2.10.2
NFPM_VERSION=2.43.0

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$REPO/backend/switchyard/__init__.py")
[ -n "$VERSION" ] || { echo "build.sh: can't read the version" >&2; exit 1; }

WORK="${WORK:-$REPO/packaging/.build}"
STAGE="$WORK/root"
OPT="$STAGE/opt/switchyard"
DIST="$REPO/dist"
CACHE="$WORK/cache"

rm -rf "$STAGE"
mkdir -p "$OPT/bin" "$CACHE" "$DIST"

fetch() { # url file
  [ -s "$CACHE/$2" ] || curl -fsSL --retry 3 -o "$CACHE/$2" "$1"
}

echo "==> Python $PYTHON_VERSION"
PY_TGZ="cpython-$PYTHON_VERSION+$PYTHON_BUILD-x86_64-unknown-linux-gnu-install_only.tar.gz"
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_BUILD/$PY_TGZ" "$PY_TGZ"
tar -xzf "$CACHE/$PY_TGZ" -C "$OPT"   # unpacks to $OPT/python
PY="$OPT/python/bin/python3"
# Parts of the standard library a server never uses.
rm -rf "$OPT/python/lib/python3.12/test" "$OPT/python/lib/python3.12/idlelib" \
  "$OPT/python/lib/python3.12/tkinter" "$OPT/python/lib/python3.12/turtledemo" \
  "$OPT/python/lib/tcl"* "$OPT/python/lib/tk"* "$OPT/python/lib/itcl"* "$OPT/python/lib/thread"* \
  "$OPT/python/share"

echo "==> Backend $VERSION"
"$PY" -m pip install --no-cache-dir --disable-pip-version-check --no-warn-script-location -q \
  "$REPO/backend"
"$PY" -m pip uninstall -y -q pip setuptools wheel >/dev/null 2>&1 || true
mkdir -p "$OPT/app"
cp "$REPO/backend/alembic.ini" "$OPT/app/"
cp -r "$REPO/backend/migrations" "$OPT/app/"
find "$OPT" -name __pycache__ -type d -prune -exec rm -rf {} +

echo "==> GUI"
(cd "$REPO/frontend" && npm ci --silent && npm run build --silent)
cp -r "$REPO/frontend/dist" "$OPT/web"
cp "$REPO/frontend/caddy/entrypoint.sh" "$OPT/bin/switchyard-web"

echo "==> Caddy $CADDY_VERSION"
CADDY_TGZ="caddy_${CADDY_VERSION}_linux_amd64.tar.gz"
fetch "https://github.com/caddyserver/caddy/releases/download/v$CADDY_VERSION/$CADDY_TGZ" "$CADDY_TGZ"
tar -xzf "$CACHE/$CADDY_TGZ" -C "$OPT/bin" caddy

echo "==> Packages"
NFPM_TGZ="nfpm_${NFPM_VERSION}_Linux_x86_64.tar.gz"
fetch "https://github.com/goreleaser/nfpm/releases/download/v$NFPM_VERSION/$NFPM_TGZ" "$NFPM_TGZ"
tar -xzf "$CACHE/$NFPM_TGZ" -C "$WORK" nfpm
export SWITCHYARD_VERSION="$VERSION" SWITCHYARD_STAGE="$STAGE"
cd "$HERE"
"$WORK/nfpm" package --config nfpm.yaml --packager deb --target "$DIST/"
"$WORK/nfpm" package --config nfpm.yaml --packager rpm --target "$DIST/"
(cd "$DIST" && sha256sum switchyard*"$VERSION"* > "SHA256SUMS")
ls -l "$DIST"
