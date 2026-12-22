#!/bin/sh
set -e

CERT_DIR="/etc/nginx/certs"
mkdir -p "$CERT_DIR"

if [ ! -f "$CERT_DIR/server.crt" ] || [ ! -f "$CERT_DIR/server.key" ]; then
    echo "[nginx] Generating self-signed TLS certificate for local/Docker HTTPS 1.3 + WSS..."
    apk add --no-cache openssl >/dev/null 2>&1 || true
    openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
        -keyout "$CERT_DIR/server.key" \
        -out "$CERT_DIR/server.crt" \
        -subj "/CN=sinorus-tradelite.local/O=SinoRus TradeLite/C=RU" >/dev/null 2>&1
fi

exec nginx -g "daemon off;"
