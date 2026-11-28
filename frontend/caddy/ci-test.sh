#!/bin/sh
# CI check for the web container's TLS modes. Needs docker, openssl and curl.
# Builds the image, then for each mode starts it and checks the GUI is served
# over the expected protocol and certificate.
set -eu

IMAGE=switchyard-web:ci
HOST=switchyard.test
WORK=$(mktemp -d)
trap 'docker rm -f sy-web >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT

docker build -q -t "$IMAGE" "$(dirname "$0")/.." >/dev/null

# A throwaway "enterprise CA" and a server cert it signed.
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=Switchyard Test CA" \
  -keyout "$WORK/ca.key" -out "$WORK/ca.crt" 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=$HOST" \
  -keyout "$WORK/tls.key" -out "$WORK/tls.csr" 2>/dev/null
printf 'subjectAltName=DNS:%s\n' "$HOST" > "$WORK/san.ext"
openssl x509 -req -in "$WORK/tls.csr" -CA "$WORK/ca.crt" -CAkey "$WORK/ca.key" \
  -CAcreateserial -days 1 -extfile "$WORK/san.ext" -out "$WORK/tls.crt" 2>/dev/null
chmod 644 "$WORK"/*

start() {
  docker rm -f sy-web >/dev/null 2>&1 || true
  docker run -d --name sy-web -p 18443:443 -p 18080:80 \
    -e SWITCHYARD_HOSTNAME=$HOST -e SWITCHYARD_API_UPSTREAM=127.0.0.1:9 \
    -v "$WORK:/certs:ro" "$@" "$IMAGE" >/dev/null
}

wait_for() {
  i=0
  until curl -s -o /dev/null "$@"; do
    i=$((i + 1))
    if [ $i -ge 30 ]; then docker logs sy-web; return 1; fi
    sleep 1
  done
}

echo "files: enterprise CA cert is served and verifies against the CA"
start -e SWITCHYARD_TLS_MODE=files
wait_for --resolve $HOST:18443:127.0.0.1 --cacert "$WORK/ca.crt" https://$HOST:18443/
curl -sf --resolve $HOST:18443:127.0.0.1 --cacert "$WORK/ca.crt" https://$HOST:18443/ | grep -q '<div id="root">'
curl -sf --resolve $HOST:18443:127.0.0.1 --cacert "$WORK/ca.crt" https://$HOST:18443/audit | grep -q '<div id="root">'
# HTTP redirects to HTTPS.
curl -s -o /dev/null -w '%{http_code}' -H "Host: $HOST" http://127.0.0.1:18080/ | grep -q '^308$'

echo "files: missing cert stops the container with a clear error"
docker rm -f sy-web >/dev/null
if docker run --rm -e SWITCHYARD_TLS_MODE=files -e SWITCHYARD_HOSTNAME=$HOST "$IMAGE" >"$WORK/out" 2>&1; then
  echo "expected failure"; exit 1
fi
grep -q "needs a readable certificate" "$WORK/out"

echo "internal: Caddy's local CA issues the cert"
start -e SWITCHYARD_TLS_MODE=internal
wait_for -k --resolve $HOST:18443:127.0.0.1 https://$HOST:18443/
docker exec sy-web cat /data/caddy/pki/authorities/local/root.crt > "$WORK/caddy-root.crt"
curl -sf --resolve $HOST:18443:127.0.0.1 --cacert "$WORK/caddy-root.crt" https://$HOST:18443/ | grep -q '<div id="root">'

echo "acme: config with an enterprise ACME directory and root is accepted"
start -e SWITCHYARD_TLS_MODE=acme -e SWITCHYARD_ACME_EMAIL=netops@example.com \
  -e SWITCHYARD_ACME_CA=https://127.0.0.1:9/acme/directory -e SWITCHYARD_ACME_CA_ROOT=/certs/ca.crt
sleep 3
docker inspect -f '{{.State.Running}}' sy-web | grep -q true
docker exec sy-web caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null

echo "off: plain HTTP"
start -e SWITCHYARD_TLS_MODE=off
wait_for http://127.0.0.1:18080/
curl -sf http://127.0.0.1:18080/ | grep -q '<div id="root">'

echo "all TLS modes OK"
