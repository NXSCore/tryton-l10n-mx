# Facturación electrónica de México (CFDI 4.0) para Tryton

**Versión de Tryton: 8.2** · Estado: **en desarrollo** (probado solo con el ambiente de pruebas de Finkok)

Módulo `account_invoice_mx_cfdi`: genera, sella, timbra, cancela e imprime el CFDI 4.0 de las
facturas de cliente desde Tryton. Timbra con **Finkok** o con un PAC simulado para demostraciones.

## Requisitos

| Componente | Versión |
|---|---|
| Tryton (`trytond`) | 8.2.x |
| Módulo `account_invoice` | 8.2.x |
| Python | 3.12 (versión probada) |
| Bibliotecas | `lxml`, `cryptography`, `xlrd`, `segno`, `weasyprint` |
| Sistema | Pango, que usa WeasyPrint (en Debian y Ubuntu: `libpango-1.0-0 libpangoft2-1.0-0`) |

No es compatible con otras series de Tryton sin adaptarlo.

## Instalación

1. Instala Tryton y las dependencias en un entorno virtual:

   ```bash
   python3 -m venv venv
   . venv/bin/activate
   pip install "trytond~=8.2.0" "trytond_account_invoice~=8.2.0" \
     lxml cryptography xlrd segno weasyprint
   ```

   Con PostgreSQL instala también `psycopg[binary]`.

2. Descarga este repositorio y enlaza el módulo en la carpeta de módulos de Tryton:

   ```bash
   git clone https://github.com/NXSCore/tryton-l10n-mx.git
   MODULES=$(python -c 'import os, trytond.modules as m; print(os.path.dirname(m.__file__))')
   ln -s "$PWD/tryton-l10n-mx/account_invoice_mx_cfdi" "$MODULES/account_invoice_mx_cfdi"
   ```

3. Crea la llave que cifra el CSD y las contraseñas:

   ```bash
   python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
   ```

   Ponla en `trytond.conf` y respáldala aparte: sin ella hay que volver a capturar esos datos.

   ```ini
   [account_invoice_mx_cfdi]
   fernet_key = LA_LLAVE_GENERADA
   ```

4. Activa el módulo con sus dependencias (haz antes un respaldo de la base):

   ```bash
   # solo si la base es nueva y está vacía:
   trytond-admin -c trytond.conf -d MI_BASE --all

   trytond-admin -c trytond.conf -d MI_BASE -m -u account_invoice_mx_cfdi --activate-dependencies
   ```

   `MI_BASE` debe existir. También puedes activarlo desde el cliente, en Administración → Módulos.

5. Reinicia el servidor `trytond`. Deja también corriendo `trytond-cron`, que reintenta los timbres
   pendientes y consulta las cancelaciones cada 15 minutos.

## Configuración

1. **Catálogos del SAT:** Contabilidad → Configuración → Catálogos SAT → Actualizar catálogos SAT.
2. **Empresa, pestaña «CFDI México»:** régimen fiscal, lugar de expedición, certificado CSD
   (`.cer`, `.key` y contraseña) y PAC con su usuario y contraseña. «PAC en modo pruebas» usa el
   ambiente de demostración de Finkok. El RFC va como identificador del tercero de la empresa.
3. **Contabilidad:** redondeo de impuestos **por línea**.
4. **Impuestos, productos y unidades:** asigna sus claves del SAT.
5. **Clientes:** RFC, régimen fiscal, uso de CFDI y código postal. Si no tiene RFC, indica en «Tipo
   de receptor CFDI» si es público en general o extranjero.
6. **Formato de números:** carga el idioma con `trytond-admin -c trytond.conf -d MI_BASE --all -l es_419` y
   elige «Spanish (Latin American)» en las preferencias del usuario: usa `1,234.56`. El idioma
   «Spanish» usa el formato de España, `1.234,56`. Para mostrar `$` antes del importe, ajústalo en
   Administración → Localización → Idiomas.
7. Para cancelar CFDI, activa «Cancelar facturas de cliente» en la empresa.

## Uso

- Con «Facturación CFDI» activa, la factura se timbra al contabilizarla. El resultado y los mensajes
  del PAC están en la pestaña «CFDI».
- Si el PAC no responde, la factura queda «Por timbrar» y se reenvía el mismo XML, sin riesgo de
  duplicar el timbre. Si lo rechaza, corrige el dato y usa el botón «Timbrar CFDI».
- Para cancelar, elige el motivo del SAT y cancela la factura. Si falta la aceptación del receptor,
  queda en «Cancelación pendiente» hasta que el SAT confirme.
- El PDF con código QR sale del menú de impresión, reporte «CFDI».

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

## Pendientes

De este módulo:

- Complemento de pago (REP 2.0) para facturas PPD
- Factura global que agrupe varias ventas (hoy cada factura a público en general lleva su propio CFDI)
- Descuentos y comercio exterior
- Empaquetado para instalar con `pip` y traducciones

Módulos siguientes:

1. Contabilidad electrónica para México
2. Plan de cuentas para México
3. Reportes contables básicos y personalizables: estado de resultados, balanza de comprobación, etc.

## Licencia

GPL-3.0 o posterior. Consulta `COPYRIGHT` y `LICENSE`.
