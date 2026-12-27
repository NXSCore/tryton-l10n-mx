# Localización de México para Tryton

[English](README.md)

**Versión de Tryton: 8.2** · Estado: **beta** (probado solo con el ambiente de pruebas de Finkok)

| Módulo | Qué hace |
|---|---|
| `account_invoice_mx_cfdi` | Genera, sella, timbra, cancela e imprime el CFDI 4.0 de las facturas de cliente, con descuentos y factura global, y sus complementos de pago 2.0 (REP). Timbra con **Finkok** o con un PAC simulado para demostraciones. |
| `account_invoice_mx_export` | Complemento de comercio exterior 2.0 en las facturas de exportación, con las fracciones arancelarias del SAT. Solo lo necesita quien exporta mercancía. Necesita el anterior. |
| `account_mx_electronic` | Contabilidad electrónica del SAT (Anexo 24, versión 1.3): catálogo de cuentas, balanza, pólizas con datos bancarios, y auxiliares de cuentas y de folios. Necesita `account_invoice_mx_cfdi`. |
| `account_mx` | Plan de cuentas basado en el código agrupador del SAT, con catálogo de impuestos (IVA, ISR, IEPS y locales), traspaso del IVA al cobrar o pagar y archivo de la DIOT. Necesita `account_invoice_mx_cfdi` y `account_mx_electronic`. |
| `account_mx_reports` | Estados financieros básicos (situación financiera, resultado integral, cambios en el capital contable y flujos de efectivo), balanza de comprobación y antigüedad de saldos por factura, en pantalla, PDF y Excel. Cada estado se puede modificar o copiar. Necesita `account_mx_electronic`. |

## Requisitos

| Componente | Versión |
|---|---|
| Tryton (`trytond`) | 8.2.x |
| Módulo `account_invoice` | 8.2.x |
| Python | 3.12 (versión probada) |
| Bibliotecas | `lxml`, `cryptography`, `xlrd`, `segno`, `weasyprint`, `openpyxl` (las instala `pip`) |
| Sistema | Pango, que usa WeasyPrint (en Debian y Ubuntu: `libpango-1.0-0 libpangoft2-1.0-0`) |

No es compatible con otras series de Tryton sin adaptarlo.

## Instalación

1. Descarga este repositorio e instala los módulos en un entorno virtual:

   ```bash
   git clone https://github.com/NXSCore/tryton-l10n-mx.git
   cd tryton-l10n-mx
   python3 -m venv venv
   . venv/bin/activate
   pip install ./account_invoice_mx_cfdi ./account_mx_electronic ./account_mx ./account_mx_reports ./account_invoice_mx_export
   ```

   Con PostgreSQL instala también `psycopg[binary]`. Si vas a modificar el código, enlaza las carpetas en
   `trytond/modules` en lugar de instalarlas, como hace `env/setup.sh`.

2. Crea la llave que cifra el CSD y las contraseñas:

   ```bash
   python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
   ```

   Ponla en `trytond.conf` y respáldala aparte: sin ella hay que volver a capturar esos datos.

   ```ini
   [account_invoice_mx_cfdi]
   fernet_key = LA_LLAVE_GENERADA
   ```

3. Activa los módulos con sus dependencias (haz antes un respaldo de la base). Si no
   quieres todo, deja solo los módulos que necesites:

   ```bash
   # solo si la base es nueva y está vacía:
   trytond-admin -c trytond.conf -d MI_BASE --all

   trytond-admin -c trytond.conf -d MI_BASE -m -u account_mx account_mx_reports --activate-dependencies
   ```

   `MI_BASE` debe existir. También puedes activarlo desde el cliente, en Administración → Módulos.

4. Reinicia el servidor `trytond`. Deja también corriendo `trytond-cron`, que reintenta los timbres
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
6. **Formato de números:** el idioma «Spanish» de Tryton usa el formato de España, `1.234,56`. Para
   ver `$1,234.56`, cambia los separadores y la posición del símbolo en Administración →
   Localización → Idiomas, y el símbolo del peso en Monedas. Los usuarios deben volver a entrar.
   El cliente web no usa esos separadores: copia además `env/custom.js` en su carpeta raíz.
7. **Métodos de pago:** asigna a cada uno su «Forma de Pago SAT» (Contabilidad → Configuración →
   Facturación). Se propone en los complementos de pago.
8. Para cancelar CFDI, activa «Cancelar facturas de cliente» en la empresa.

### Plan de cuentas

Haz esto **después** de actualizar los catálogos del SAT, para que los impuestos queden con su clave:

1. Abre Contabilidad → Configuración → Plantillas → Crear plan de cuentas desde plantilla y elige
   «Plan de cuentas de México (código agrupador del SAT)». El asistente propone clientes 105.01.000,
   proveedores 201.01.000, compras 502.01.000 e ingresos 401.01.000.
2. Si creaste el plan antes que los catálogos, usa «Actualizar plan de cuentas desde plantilla».

Es para una empresa que todavía no tiene plan de cuentas: no sustituye ni convierte uno existente.

- Tiene todas las cuentas del Anexo 24, salvo el código 000 del sector financiero. Se registra en las
  subcuentas (102.01.000); las de mayor (102.00.000) solo suman.
- Todas las cuentas usan el formato 3.2.3. Los dos primeros segmentos coinciden con el código agrupador y el
  último es para tus propias cuentas: por ejemplo, 102.01.001 para un banco, debajo de la 102.01.000 y con el
  código agrupador 102.01. Es la misma estructura que trae CONTPAQi para el catálogo del SAT. Al SAT se envían los dos: tu número de cuenta y el código agrupador.
- Si ya tenías el plan con la numeración anterior (102.01), «Actualizar plan de cuentas desde plantilla» cambia
  los números sin afectar los asientos. Hazlo antes de enviar tu primer catálogo al SAT, o vuelve a enviarlo.
- **IVA:** ventas y compras al 16 %, 8 % (región fronteriza), 0 % y exento. **Retenciones:** ISR 10 % y
  1.25 % (RESICO), IVA 2/3 y 4 % (autotransporte).
- **IVA de importación:** para servicios e intangibles del extranjero, un solo impuesto registra el IVA
  acreditable y el causado sin cambiar lo que se paga al proveedor. Para bienes, el IVA del pedimento se
  captura en la factura de la aduana o del agente aduanal, con el proveedor extranjero y el número de
  pedimento en el renglón del impuesto. Ambos llegan a la DIOT al pagar. No incluye el IEPS de importación,
  el crédito fiscal de empresas certificadas ni las retenciones de ISR a residentes en el extranjero.
- **Impuestos archivados:** otros 128 vienen creados pero inactivos, para activar solo los que uses en
  Contabilidad → Configuración → Impuestos (busca con «Activo: No»): IEPS por tasa y bebidas
  saborizadas por litro, ISR 20 %, IVA 16 % (desperdicios) y 5.3333 % (frontera), 5 al millar,
  cedulares de Guanajuato, Nayarit, Durango y Morelos, e impuesto sobre hospedaje por estado.
  Actualizar el plan respeta los que hayas activado o desactivado.
- El IEPS forma parte de la base del IVA: ponlos juntos en la línea de la factura.
- Honorarios, arrendamiento, fletes y otros gastos ya proponen sus impuestos y retenciones.
- Reglas de impuestos para región fronteriza, exportación e importación; se asignan en cada tercero.
- Los códigos de impuestos suman lo facturado en el periodo, no lo cobrado o pagado. Sirven para
  conciliar; para la declaración usa el reporte de impuestos cobrados y pagados.
- Pide a tu contador que revise las cuentas y tasas antes de usarlo en producción.

## Uso

- Con «Facturación CFDI» activa, la factura se timbra al contabilizarla. El resultado y los mensajes
  del PAC están en la pestaña «CFDI».
- Si el PAC no responde, la factura queda «Por timbrar» y se reenvía el mismo XML, sin riesgo de
  duplicar el timbre. Si lo rechaza, corrige el dato y usa el botón «Timbrar CFDI».
- Para cancelar, elige el motivo del SAT y cancela la factura. Si falta la aceptación del receptor,
  queda en «Cancelación pendiente» hasta que el SAT confirme.
- El PDF con código QR sale del menú de impresión, reporte «CFDI».

### Descuentos

- En la línea de la factura captura el «Precio antes de descuento» y el «Descuento»; el precio unitario se
  calcula solo. El CFDI y el PDF muestran el descuento. En la contabilidad queda el importe neto.
- Una línea con importe negativo también se informa como descuento, repartido entre las demás líneas con los
  mismos impuestos.
- Si usas el módulo `sale_discount` de Tryton, la factura toma el descuento de la venta.

### Factura global

1. En la empresa, pestaña «CFDI México», elige la «Periodicidad de la factura global». Si la dejas vacía, cada
   venta a público en general lleva su propio CFDI.
2. Las facturas a público en general se contabilizan como siempre, pero no se timbran: quedan «En factura
   global». Para timbrar una por separado, desmarca «Incluir en la factura global».
3. Al cerrar el periodo usa Contabilidad → Facturación → Facturas globales → Crear factura global, revisa el
   borrador y usa «Timbrar». El SAT pide emitirla dentro de las 24 horas siguientes al cierre.

Ten en cuenta:

- Lleva un renglón por venta con el número de la factura, y la forma de pago de la venta de mayor importe.
- Las devoluciones de ventas aún no informadas se restan de ellas. Si la global ya se timbró, la nota de
  crédito lleva su propio CFDI relacionado con ella.
- Si un cliente pide su factura después, haz la nota de crédito de esa venta y una factura nueva a su nombre.
  También puedes cancelar la global con el motivo 04, cancelar la venta y volver a crear la global: la nueva
  sustituye a la cancelada.
- Las semanas se cortan a fin de mes. La periodicidad bimestral es solo para el régimen 621.
- No admite retenciones ni impuestos locales.

### IVA cobrado y pagado

El IVA de una factura se registra como no cobrado (209.01.000) o pendiente de pago (119.01.000). Al registrar
el cobro o el pago se contabiliza solo un asiento que traspasa la parte proporcional a 208.01.000 o
118.01.000. Lo mismo pasa con el IEPS, el IVA retenido y el impuesto sobre hospedaje.

- Contabilidad → Informes → «Impuestos cobrados y pagados» da la base y el impuesto por tasa en el
  periodo, incluidos 0 % y exento. «Impuestos cobrados y pagados por factura» da el detalle.
- Si reviertes un cobro y lo quitas de la factura, se registra el asiento contrario.
- Si el periodo del pago ya está cerrado, el traspaso se registra con la fecha de hoy.
- La cuenta de destino se define en cada impuesto, en «Cuenta al cobrar o pagar».
- **Si ya usabas el plan de cuentas**, actualízalo desde la plantilla para que tome esas cuentas. Las
  facturas ya cobradas se traspasan al usar «Procesar» en cada una; si ya hiciste esos asientos a
  mano, no la uses, porque se duplicarían.

Ten en cuenta:

- En facturas en moneda extranjera, el IVA y las retenciones se declaran al tipo de cambio de cada pago. La
  diferencia con lo que registró la factura se descuenta de la ganancia o pérdida cambiaria.
- Si ya tenías facturas en moneda extranjera cobradas en parte, al registrar otro cobro o usar «Procesar» se
  ajustan también sus traspasos anteriores a ese criterio.
- Todo lo que salda la factura cuenta como cobro, también un ajuste o castigo.

### Impuestos locales

Marca «Impuesto local» en el impuesto para que el CFDI lo lleve en el complemento de impuestos locales, como
en el hospedaje, los cedulares o el 5 al millar. Debe ser un porcentaje, y no se admite en facturas a
público en general. Las tasas locales cambian cada año: confírmalas con tu contador.

### Complementos de pago (facturas PPD)

1. Registra el cobro de la factura como siempre, con el asistente de pago. Por cada cobro se prepara
   un borrador en Contabilidad → Facturación → Complementos de pago.
2. Revisa la fecha y la forma de pago, agrega si quieres el número de operación y usa «Timbrar». La
   parcialidad, los saldos y los impuestos se calculan solos, y descuentan las notas de crédito.
3. Para corregir uno ya timbrado, cancélalo y usa «Preparar complementos de pago» en la pestaña
   «CFDI» de la factura. El nuevo conserva el número de parcialidad.

Ten en cuenta:

- El pago puede estar en otra moneda, por ejemplo una factura en dólares cobrada en pesos. Se propone la
  moneda del asiento; cámbiala en el borrador, o indica «Moneda del pago» en el método de pago para que
  siempre se proponga esa. El asistente de pago registra los cobros en la moneda de la factura, así que
  conviene indicarla en los métodos de tus cuentas en pesos.
- El importe en pesos es el del asiento del cobro, según el tipo de cambio de Tryton en esa fecha: si el
  banco depositó otra cantidad, corrígelo antes de timbrar.
- Un depósito que paga varias facturas genera un solo complemento si se contabiliza en un solo
  asiento. El asistente de pago hace un asiento, y por tanto un complemento, por factura.
- Si reviertes el asiento de un cobro ya declarado, cancela también su complemento: Tryton no lo
  hace por ti.

### Contabilidad electrónica

1. Si no usas el plan de cuentas `account_mx`, captura en cada cuenta con movimientos su código y su «Código agrupador SAT». Los 1,080 códigos del
   Anexo 24 de 2026 vienen incluidos. Las cuentas sin código agrupador no se envían; si una tiene
   movimientos, el asistente te avisa cuál es.
2. En las facturas de proveedor captura el «Folio fiscal del proveedor»; se informa en las pólizas.
3. Abre Contabilidad → Informes → Contabilidad electrónica (SAT), elige el archivo y el mes, y
   descarga el ZIP con el nombre que pide el SAT. Súbelo tú al Buzón Tributario: el módulo no lo envía.

Ten en cuenta:

- Cada archivo se valida contra el esquema oficial del SAT antes de entregarse.
- Solo cuentan los asientos contabilizados; si hay borradores en el mes, sale un aviso.
- El mes 13 usa los periodos de tipo «Ajuste» del año. Cierra cada ejercicio para que las cuentas de
  resultados empiecen el siguiente en cero.
- Las pólizas informan cómo se pagó en los apuntes de caja y bancos (códigos 101 y 102). Captura las cuentas
  bancarias de tu empresa y de los terceros con su CLABE como número de tipo «Otro»: de ahí sale el banco. En
  los métodos de pago indica la forma de pago del SAT y la cuenta de la empresa.
- El asistente de pago pide la cuenta del tercero y el número de cheque. En los demás asientos, o si falta un
  dato, se completan en la pestaña «Pago (SAT)» del asiento, aunque ya esté contabilizado. Un aviso lista los
  asientos incompletos.
- Los bancos que no están en el catálogo del Anexo 24 se informan como 999, y las formas de pago que no
  están en él, como la tarjeta de débito, como 99 «Otros».

### Estados financieros y balanza

1. Abre Contabilidad → Informes → Estados financieros y elige el estado y las fechas. Puedes comparar con otro
   periodo, y abrir un renglón para ver sus apuntes.
2. Con el menú de impresión obtienes el PDF o la hoja de cálculo. «Desglosar cuentas» agrega las cuentas de cada
   renglón. El de cambios en el capital contable lleva una columna por componente en el PDF y en la hoja de
   cálculo; en pantalla solo se ve el total.
3. Para personalizarlo, duplica el estado en Contabilidad → Configuración → Contabilidad general → Estados
   financieros, asígnale tu empresa y cambia sus renglones. Las cuentas se eligen por código agrupador
   (`101-103, 105, !105.02`) y los totales con fórmulas (`NREV - COGS`).
4. La balanza está en Contabilidad → Informes → Balanza de comprobación (México).
5. La antigüedad de saldos está en Contabilidad → Informes → Antigüedad de saldos (México). Elige clientes o
   proveedores y la fecha; cada renglón es una factura, o un anticipo sin factura, y se abre con doble clic. El PDF
   y la hoja de cálculo comparan el total con el saldo de las cuentas. Un pago parcial cubre primero el
   vencimiento más antiguo de su factura. Las facturas en otra moneda conservan el tipo de cambio de su asiento.

Ten en cuenta:

- Siguen la estructura de las NIF B-6, B-3, B-4 y B-2 (flujos de efectivo por método indirecto), pero tu contador
  debe revisar la presentación y agregar las notas.
- Usa un diario de tipo «Situación» para el cierre del ejercicio: así el resultado del año cerrado se conserva.
- Si una cuenta falta en un estado, su importe sale en un renglón aparte en lugar de perderse.

## Facturas de exportación

El módulo `account_invoice_mx_export` agrega el complemento de comercio exterior, obligatorio al vender mercancía con
exportación definitiva (clave de pedimento A1).

1. Actualiza los catálogos del SAT: el mismo asistente carga las fracciones arancelarias.
2. **Empresa:** su dirección necesita calle, país y un código postal del SAT. Una persona física necesita su CURP.
3. **Productos:** cada uno necesita código y fracción arancelaria de 10 dígitos. Si la fracción se mide en otra unidad,
   por ejemplo kilogramos para algo que vendes por pieza, indica su «Cantidad en aduana». El flete y otros servicios
   usan una unidad con clave `E48`.
4. **Clientes:** elige «Extranjero sin RFC», agrega su identificador fiscal y completa su dirección. Para Estados
   Unidos y Canadá el estado es obligatorio.
5. **Factura:** pon «02» en «Exportación» y llena la pestaña «Comercio exterior». Si falta algo, un mensaje indica qué.

No incluye traslados sin venta (CFDI tipo T) ni Carta Porte.

## DIOT

Contabilidad → Informes → DIOT (SAT) genera el archivo de carga masiva de 54 campos, para periodos
desde enero de 2025, a partir del IVA pagado en el mes.

- **Proveedores:** indica su «Tipo de operación (DIOT)», en la misma pestaña que el RFC. Si una factura es
  distinta, cámbialo en ella. Sin ese dato, un proveedor nacional se informa como «85 - Otros».
- **Extranjeros:** elige «Extranjero sin RFC» en «Tipo de receptor CFDI», agrega su número de
  identificación fiscal y pon el país en la dirección de la factura.
- **Impuestos:** cada uno tiene su «Concepto en la DIOT» y su acreditamiento. Si tus compras son de la
  frontera sur, cambia el concepto del IVA 8%. Si ya tenías el plan de cuentas, actualízalo desde su
  plantilla para llenar los conceptos.
- **Actividades mixtas:** marca el IVA como «Acreditable en proporción» e indica la proporción al generar.
- Las notas de crédito van como devoluciones. Si superan lo pagado en el mes, el excedente no va en el
  archivo y se avisa.
- El manifiesto de efectos fiscales siempre va como «01 Sí». Cámbialo en el archivo si no aplica.
- Las compras sin ningún impuesto no se informan; usa «IVA 0%» o «IVA exento».
- No se ha probado todavía en el portal del SAT: revisa el resultado con tu contador.

## Ambiente de demostración

Requiere `uv` y `npm`. Crea una base SQLite con empresa, clientes y facturas de ejemplo.
Cada ejecución de `setup.sh` borra y vuelve a crear esa base.

```bash
cd env
./setup.sh
./run.sh      # http://localhost:8010, usuario admin, contraseña admin
```

## Pruebas

Desde fuera del repositorio, con el entorno virtual activo y `proteus~=8.2.0` y `trytond_sale_discount~=8.2.0` instalados:

```bash
for m in account_invoice_mx_cfdi account_mx_electronic account_mx account_mx_reports; do
  DB_NAME=:memory: python -m unittest discover -s trytond.modules.$m
done
```

## Pendientes

- Complemento de comercio exterior
- Antigüedad de saldos con formato de México
- IEPS de importación, crédito fiscal de empresas certificadas y retenciones a residentes en el extranjero

## Licencia

GPL-3.0 o posterior. Consulta `COPYRIGHT` y `LICENSE`.
