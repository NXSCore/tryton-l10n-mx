#!/usr/bin/env bash
# Crea un ambiente de prueba de Tryton 8.2 con los módulos de México
# con base SQLite, cliente web (sao) y datos demo.
set -euo pipefail
ENV_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$ENV_DIR/.." && pwd)"
DB_NAME="${DB_NAME:-demo_mx}"
VENV="$ENV_DIR/.venv"

echo "==> Entorno virtual"
[ -x "$VENV/bin/python" ] || uv venv -q -p 3.12 "$VENV"
uv pip install -q -p "$VENV/bin/python" \
    "trytond~=8.2.0" "trytond_account_invoice~=8.2.0" "trytond_bank~=8.2.0" "proteus~=8.2.0" \
    lxml cryptography xlrd segno weasyprint openpyxl

echo "==> Enlazando los módulos"
MODULES="$("$VENV/bin/python" -c 'import trytond.modules as m, os; print(os.path.dirname(m.__file__))')"
for module in account_invoice_mx_cfdi account_mx_electronic account_mx account_mx_reports account_invoice_mx_export; do
    ln -sfn "$REPO_DIR/$module" "$MODULES/$module"
done

echo "==> Cliente web (sao)"
if [ ! -f "$ENV_DIR/sao/node_modules/tryton-sao/dist/tryton-sao.js" ]; then
    mkdir -p "$ENV_DIR/sao"
    echo '{"name": "sao-env", "private": true}' > "$ENV_DIR/sao/package.json"
    (cd "$ENV_DIR/sao" && npm install --silent --no-audit --no-fund tryton-sao@~8.2.0)
fi
# sao busca sus dependencias en <raíz web>/node_modules
ln -sfn .. "$ENV_DIR/sao/node_modules/tryton-sao/node_modules"
cp "$ENV_DIR/custom.js" "$ENV_DIR/sao/node_modules/tryton-sao/custom.js"

echo "==> Configuración"
mkdir -p "$ENV_DIR/db" "$ENV_DIR/output"
rm -f "$ENV_DIR/output/"*.xml
cat > "$ENV_DIR/trytond.conf" <<CONF
[database]
uri = sqlite://
path = $ENV_DIR/db

[web]
listen = localhost:8010
root = $ENV_DIR/sao/node_modules/tryton-sao

[session]
super_pwd =

[account_invoice_mx_cfdi]
fernet_key = $("$VENV/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
CONF
chmod 600 "$ENV_DIR/trytond.conf"

echo "==> Base de datos '$DB_NAME'"
rm -f "$ENV_DIR/db/$DB_NAME.sqlite"{,-wal,-shm}
touch "$ENV_DIR/db/$DB_NAME.sqlite"
echo admin > "$ENV_DIR/.adminpass"
TRYTONPASSFILE="$ENV_DIR/.adminpass" "$VENV/bin/trytond-admin" \
    -c "$ENV_DIR/trytond.conf" -d "$DB_NAME" --all --email admin@example.com \
    -l es -v 2>&1 | grep -v "^INFO" || true

echo "==> Datos demo"
"$VENV/bin/python" "$ENV_DIR/demo_data.py" "$ENV_DIR/trytond.conf" "$DB_NAME"

cat <<MSG

Listo.  Arranque el servidor con:  $ENV_DIR/run.sh
Abra http://localhost:8010/  base: $DB_NAME  usuario: admin  contraseña: admin
MSG
