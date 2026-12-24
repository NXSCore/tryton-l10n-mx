#!/usr/bin/env bash
# Servidor de un solo hilo: el backend SQLite no soporta peticiones en paralelo.
ENV_DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$ENV_DIR/.venv/bin/python" "$ENV_DIR/serve.py" "$ENV_DIR/trytond.conf" "${DB_NAME:-demo_mx}"
