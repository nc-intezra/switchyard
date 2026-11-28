# TLS certificates for TLS mode `files`

Put the certificate and key that your enterprise CA issued for
`SWITCHYARD_HOSTNAME` here. Nothing in this folder except this README is
committed.

| File | Contents |
| --- | --- |
| `tls.crt` | PEM server certificate, followed by any intermediate CA certificates |
| `tls.key` | PEM private key (unencrypted) |

For an AD CS (Microsoft) CA, a typical flow is:

```sh
openssl req -new -newkey rsa:2048 -nodes \
  -keyout tls.key -out switchyard.csr \
  -subj "/CN=switchyard.corp.example.com" \
  -addext "subjectAltName=DNS:switchyard.corp.example.com"
# Submit switchyard.csr with the Web Server template, download the cert as
# Base 64 with the chain, then:
cat switchyard.cer intermediate.cer > tls.crt
chmod 600 tls.key
```

After replacing a certificate, reload without downtime:

```sh
docker compose exec web caddy reload --config /etc/caddy/Caddyfile
```
