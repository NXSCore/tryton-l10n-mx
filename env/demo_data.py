"""Carga datos demo de facturación mexicana en una base Tryton.

Uso: python demo_data.py trytond.conf demo_mx
"""
import datetime as dt
import os
import sys
from decimal import Decimal

from proteus import Model, Wizard
from proteus import config as pconfig

conf_file, database = sys.argv[1], sys.argv[2]
ENV_DIR = os.path.dirname(os.path.abspath(conf_file))
config = pconfig.set_trytond(database, config_file=conf_file)

from trytond.modules.account.tests.tools import (  # noqa: E402
    create_chart, create_fiscalyear, create_tax, get_accounts)
from trytond.modules.account_invoice.tests.tools import (  # noqa: E402
    set_fiscalyear_invoice_sequences)
from trytond.modules.account_invoice_mx_cfdi.tests.tools import (  # noqa
    create_test_csd, sat)
from trytond.modules.company.tests.tools import (  # noqa: E402
    create_company, get_company)

print("  activando módulos")
Module = Model.get('ir.module')
module, = Module.find([('name', '=', 'account_mx_electronic')])
module.click('activate')
Wizard('ir.module.activate_upgrade').execute('upgrade')

print("  catálogos SAT (catCFDI vigente incluido en el módulo)")
update = Wizard('mx.sat.catalog.update')
update.form.source = 'snapshot'
update.execute('update')
print('    ' + update.form.summary.replace('\n', '\n    '))

print("  empresa emisora + CSD de prueba")
Party = Model.get('party.party')
emisor = Party(name='Escuela Kemper Urgate',
    mx_regimen_fiscal=sat('c_RegimenFiscal', '601'))
emisor.identifiers.new(type='mx_vat', code='EKU9003173C9')
address, = emisor.addresses
address.street = 'Av. Juárez 100'
address.postal_code = '42501'
address.city = 'Pachuca'
emisor.save()
create_company(party=emisor, currency='MXN')
Currency = Model.get('currency.currency')
mxn, = Currency.find([('code', '=', 'MXN')])
mxn.symbol = '$'
mxn.save()
company = get_company()
cer, key, password = create_test_csd()
os.makedirs(os.path.join(ENV_DIR, 'csd'), exist_ok=True)
for name, data in [('demo.cer', cer), ('demo.key', key)]:
    with open(os.path.join(ENV_DIR, 'csd', name), 'wb') as f:
        f.write(data)
company.mx_cfdi_enabled = True
company.mx_regimen_fiscal = sat('c_RegimenFiscal', '601')
company.mx_lugar_expedicion = sat('c_CodigoPostal', '42501')
company.mx_csd_certificate = cer
company.mx_csd_key = key
company.mx_csd_password = password
company.mx_pac = 'demo'
company.timezone = 'America/Mexico_City'
company.cancel_invoice_out = True
company.save()

print("  plan contable, ejercicio y secuencias")
create_chart(company)
fiscalyear = set_fiscalyear_invoice_sequences(create_fiscalyear())
fiscalyear.click('create_period')
accounts = get_accounts()
AccountConfig = Model.get('account.configuration')
account_config = AccountConfig(1)
account_config.tax_rounding = 'line'
account_config.save()

print("  códigos agrupadores de las cuentas que usa la demo")
CodigoAgrupador = Model.get('mx.sat.codigo_agrupador')
for name, code in [('receivable', '105.01'), ('payable', '201.01'),
        ('revenue', '401.01'), ('cash', '102.01'), ('tax', '208.01')]:
    account = accounts[name]
    account.mx_codigo_agrupador, = CodigoAgrupador.find(
        [('code', '=', code)])
    account.save()

print("  impuestos")


def tax(rate, name, impuesto):
    t = create_tax(Decimal(rate))
    t.name = t.description = name
    t.mx_impuesto = sat('c_Impuesto', impuesto)
    t.save()
    return t


iva16 = tax('.16', 'IVA 16%', '002')
ret_isr = tax('-.10', 'Retención ISR 10%', '001')
ret_iva = tax('-.106667', 'Retención IVA 2/3', '002')

print("  clientes")
cliente = Party(name='Universidad Robotica Española',
    mx_regimen_fiscal=sat('c_RegimenFiscal', '601'),
    mx_uso_cfdi=sat('c_UsoCFDI', 'G03'))
cliente.identifiers.new(type='mx_vat', code='URE180429TM6')
address, = cliente.addresses
address.postal_code = '86991'
address.city = 'Villahermosa'
cliente.save()
publico = Party(
    name='Mostrador (público en general)', mx_tipo_receptor='publico')
publico.save()

print("  productos")
ProductCategory = Model.get('product.category')
ProductUom = Model.get('product.uom')
ProductTemplate = Model.get('product.template')
unit, = ProductUom.find([('name', '=', 'Unit')])
unit.mx_clave_unidad = sat('c_ClaveUnidad', 'H87')
unit.save()
hour, = ProductUom.find([('name', '=', 'Hour')])
hour.mx_clave_unidad = sat('c_ClaveUnidad', 'HUR')
hour.save()


def category(name, taxes):
    c = ProductCategory(name=name, accounting=True)
    c.account_revenue = accounts['revenue']
    c.account_expense = accounts['expense']
    Tax = Model.get('account.tax')
    c.customer_taxes.extend([Tax(t.id) for t in taxes])
    c.save()
    return c


def product(name, code, clave, uom, price, cat):
    t = ProductTemplate(name=name, type='service', default_uom=uom)
    t.list_price = Decimal(price)
    t.account_category = cat
    t.mx_clave_prod_serv = sat('c_ClaveProdServ', clave)
    t.save()
    p, = t.products
    p.code = code
    p.save()
    return p


servicios = category('Servicios profesionales', [iva16, ret_isr, ret_iva])
bienes = category('Equipo de cómputo', [iva16])
consultoria = product(
    'Consultoría TI', 'CONS-01', '80101507', hour, '850', servicios)
laptop = product('Laptop 14"', 'LAP-14', '43211503', unit, '18500', bienes)

print("  facturas")
Invoice = Model.get('account.invoice')


def invoice(party, lines, post=True, **values):
    inv = Invoice(type='out', party=party, **values)
    for prod, qty in lines:
        line = inv.lines.new()
        line.product = prod
        line.quantity = qty
        line.unit_price = prod.template.list_price
    inv.save()
    if post:
        inv.click('post')
    return inv


f1 = invoice(cliente, [(consultoria, 10)])
f2 = invoice(cliente, [(laptop, 2)],
    mx_metodo_pago=sat('c_MetodoPago', 'PPD'))
print("  cobro parcial de la factura PPD y su complemento de pago")
Journal = Model.get('account.journal')
PaymentMethod = Model.get('account.invoice.payment.method')
cash_journal, = Journal.find([('type', '=', 'cash')])
transferencia = PaymentMethod(
    name='Transferencia', journal=cash_journal,
    credit_account=accounts['cash'], debit_account=accounts['cash'],
    mx_forma_pago=sat('c_FormaPago', '03'))
transferencia.save()
Pago = Model.get('mx.cfdi.pago')
for amount, stamp in [('20000', True), ('5000', False)]:
    pay = Wizard('account.invoice.pay', [f2])
    pay.form.amount = Decimal(amount)
    pay.form.payment_method = transferencia
    pay.execute('choice')
    pay.form.type = 'partial'
    pay.execute('pay')
    f2.reload()
    if stamp:
        pago, = Pago.find([])
        pago.click('mx_stamp')
f3 = invoice(publico, [(laptop, 1)],
    mx_forma_pago=sat('c_FormaPago', '04'))
invoice(cliente, [(consultoria, 4), (laptop, 1)], post=False)

out = os.path.join(ENV_DIR, 'output')
for inv in (f1, f2, f3):
    inv.reload()
    path = os.path.join(out, '%s_%s.xml' % (inv.number, inv.mx_cfdi_uuid))
    with open(path, 'wb') as f:
        f.write(inv.mx_cfdi_xml)
    print("    %s  %s  total %s  UUID %s" % (
            inv.number, inv.party.name, inv.total_amount, inv.mx_cfdi_uuid))
print("  XML en", out)

print("  cerrando el asistente de configuración y usuario en español")
ConfigItem = Model.get('ir.module.config_wizard.item')
for item in ConfigItem.find([('state', '!=', 'done')]):
    item.state = 'done'
    item.save()
Lang = Model.get('ir.lang')
# Formato de México: 1,234.56 y el signo de pesos antes del importe
es, = Lang.find([('code', '=', 'es')])
es.translatable = True
es.decimal_point = es.mon_decimal_point = '.'
es.thousands_sep = es.mon_thousands_sep = ','
es.p_cs_precedes = es.n_cs_precedes = True
es.p_sep_by_space = es.n_sep_by_space = False
es.save()
User = Model.get('res.user')
admin, = User.find([('login', '=', 'admin')])
admin.language = es
admin.save()
