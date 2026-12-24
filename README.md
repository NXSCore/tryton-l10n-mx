# Facturación electrónica de México (CFDI 4.0) para Tryton

**Versión de Tryton: 8.2** · Estado: **en desarrollo** (todavía no emite facturas con validez fiscal)

Módulo `account_invoice_mx_cfdi`: genera, sella y timbra el CFDI 4.0 de las facturas de cliente
desde Tryton. Por ahora solo timbra con un PAC simulado, útil para pruebas y demostraciones.

## Requisitos

| Componente | Versión |
|---|---|
| Tryton (`trytond`) | 8.2.x |
| Módulo `account_invoice` | 8.2.x |
| Python | 3.12 (versión probada) |
| Bibliotecas | `lxml`, `cryptography`, `xlrd` |

No es compatible con otras series de Tryton sin adaptarlo.

## Instalación

1. Instala Tryton y las dependencias en un entorno virtual:

   ```bash
   python3 -m venv venv
   . venv/bin/activate
   pip install "trytond~=8.2.0" "trytond_account_invoice~=8.2.0" lxml cryptography xlrd
   ```

   Con PostgreSQL instala también `psycopg[binary]`.

2. Descarga este repositorio y enlaza el módulo en la carpeta de módulos de Tryton:

   ```bash
   git clone https://github.com/NXSCore/tryton-l10n-mx.git
   MODULES=$(python -c 'import os, trytond.modules as m; print(os.path.dirname(m.__file__))')
   ln -s "$PWD/tryton-l10n-mx/account_invoice_mx_cfdi" "$MODULES/account_invoice_mx_cfdi"
   ```

3. Activa el módulo con sus dependencias (haz antes un respaldo de la base):

   ```bash
   # solo si la base es nueva y está vacía:
   trytond-admin -c trytond.conf -d MI_BASE --all

   trytond-admin -c trytond.conf -d MI_BASE -m -u account_invoice_mx_cfdi --activate-dependencies
   ```

   `MI_BASE` debe existir. También puedes activarlo desde el cliente, en Administración → Módulos.

4. Reinicia el servidor `trytond`.

## Configuración

1. **Catálogos del SAT:** Contabilidad → Configuración → Catálogos SAT → Actualizar catálogos SAT.
2. **Empresa, pestaña «CFDI México»:** régimen fiscal, lugar de expedición, certificado CSD
   (`.cer`, `.key` y contraseña) y PAC. El RFC va como identificador del tercero de la empresa.
3. **Contabilidad:** redondeo de impuestos **por línea**.
4. **Impuestos, productos y unidades:** asigna sus claves del SAT.
5. **Clientes:** RFC, régimen fiscal, uso de CFDI y código postal.
6. Para cancelar CFDI, activa «Cancelar facturas de cliente» en la empresa.

Con «Facturación CFDI» activa, la factura se timbra al contabilizarla.

## Ambiente de demostración

Requiere `uv` y `npm`. Crea una base SQLite con empresa, clientes y facturas de ejemplo.
Cada ejecución de `setup.sh` borra y vuelve a crear esa base.

```bash
cd env
./setup.sh
./run.sh      # http://localhost:8010, usuario admin, contraseña admin
```

## Pruebas

Desde fuera del repositorio, con el entorno virtual activo y `proteus~=8.2.0` instalado:

```bash
DB_NAME=:memory: python -m unittest \
  trytond.modules.account_invoice_mx_cfdi.tests.test_module \
  trytond.modules.account_invoice_mx_cfdi.tests.test_scenario
```

## Qué falta

- Conexión con un PAC real y consulta del estatus de cancelación
- Factura global y facturas a público en general, clientes extranjeros
- Complemento de pago (REP 2.0) para facturas PPD
- Descuentos y comercio exterior
- Representación impresa (PDF con QR) y envío por correo
- Protección del CSD y de las contraseñas guardadas
- Empaquetado para instalar con `pip`

## Licencia

GPL-3.0 o posterior. Consulta `COPYRIGHT` y `LICENSE`.
