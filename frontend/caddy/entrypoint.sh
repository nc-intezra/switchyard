#!/bin/sh
# Writes the Caddyfile for the chosen TLS mode, then starts Caddy.
#
#   SWITCHYARD_TLS_MODE=internal  Caddy issues the cert from its own local CA (default)
#   SWITCHYARD_TLS_MODE=acme      Caddy gets the cert over ACME: Let's Encrypt, or an
#                                 enterprise ACME CA (step-ca, AD CS with an ACME
#                                 gateway, Vault PKI, ...) via SWITCHYARD_ACME_CA
#   SWITCHYARD_TLS_MODE=files     Use a cert and key issued by your enterprise CA,
#                                 mounted at /certs (tls.crt with the full chain, tls.key)
#   SWITCHYARD_TLS_MODE=off       Plain HTTP, for when TLS ends at another proxy
set -eu

MODE="${SWITCHYARD_TLS_MODE:-internal}"
HOST="${SWITCHYARD_HOSTNAME:-localhost}"
CERT="${SWITCHYARD_TLS_CERT_FILE:-/certs/tls.crt}"
KEY="${SWITCHYARD_TLS_KEY_FILE:-/certs/tls.key}"
API="${SWITCHYARD_API_UPSTREAM:-api:8000}"
OUT="${CADDYFILE:-/etc/caddy/Caddyfile}"
ROOT="${SWITCHYARD_WEB_ROOT:-/srv}"
CADDY_BIN="${CADDY_BIN:-caddy}"

fail() {
  echo "switchyard-web: $*" >&2
  exit 1
}

case "$HOST" in
  *[!A-Za-z0-9.-]*) fail "SWITCHYARD_HOSTNAME must be a plain hostname, got '$HOST'" ;;
esac

case "$MODE" in
  internal)
    SITE="https://$HOST"
    TLS="tls internal"
    ;;
  acme)
    SITE="https://$HOST"
    TLS="tls ${SWITCHYARD_ACME_EMAIL:-} {"
    if [ -n "${SWITCHYARD_ACME_CA:-}" ]; then
      TLS="$TLS
		ca ${SWITCHYARD_ACME_CA}"
    fi
    if [ -n "${SWITCHYARD_ACME_CA_ROOT:-}" ]; then
      [ -r "$SWITCHYARD_ACME_CA_ROOT" ] || fail "SWITCHYARD_ACME_CA_ROOT not readable: $SWITCHYARD_ACME_CA_ROOT"
      TLS="$TLS
		ca_root ${SWITCHYARD_ACME_CA_ROOT}"
    fi
    TLS="$TLS
	}"
    ;;
  files)
    SITE="https://$HOST"
    [ -r "$CERT" ] || fail "TLS mode 'files' needs a readable certificate at $CERT"
    [ -r "$KEY" ] || fail "TLS mode 'files' needs a readable private key at $KEY"
    TLS="tls $CERT $KEY"
    ;;
  off)
    SITE=":80"
    TLS=""
    ;;
  *)
    fail "SWITCHYARD_TLS_MODE must be internal, acme, files or off, got '$MODE'"
    ;;
esac

cat > "$OUT" <<EOF
{
	# The local CA's root lives in Caddy's data directory; it isn't installed
	# in the system trust store.
	skip_install_trust
	servers {
		trusted_proxies static private_ranges
	}
}

$SITE {
	$TLS

	encode gzip

	header {
		X-Content-Type-Options nosniff
		X-Frame-Options DENY
		Referrer-Policy same-origin
		-Server
	}

	handle /api/* {
		reverse_proxy $API
	}

	handle /metrics {
		reverse_proxy $API
	}

	handle {
		root * $ROOT
		try_files {path} /index.html
		file_server
	}
}
EOF

echo "switchyard-web: TLS mode '$MODE' for $HOST"
[ "${SWITCHYARD_WEB_DRY_RUN:-}" = "1" ] && { cat "$OUT"; exit 0; }
exec "$CADDY_BIN" run --config "$OUT" --adapter caddyfile
