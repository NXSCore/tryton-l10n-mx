===============================================
Payment Complement in Foreign Currency Scenario
===============================================

Imports::

    >>> import datetime as dt
    >>> from decimal import Decimal

    >>> from cryptography.fernet import Fernet
    >>> from lxml import etree

    >>> from proteus import Model, Wizard
    >>> from trytond import config as trytond_config
    >>> from trytond.modules.account.tests.tools import (
    ...     create_chart, create_fiscalyear, create_tax, get_accounts)
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.account_invoice_mx_cfdi import pac
    >>> from trytond.modules.account_invoice_mx_cfdi.tests.tools import (
    ...     create_test_csd, sat)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.modules.currency.tests.tools import get_currency
    >>> from trytond.tests.tools import activate_modules, assertEqual

Set the key that encrypts the secrets::

    >>> section = 'account_invoice_mx_cfdi'
    >>> if not trytond_config.has_section(section):
    ...     trytond_config.add_section(section)
    >>> trytond_config.set(
    ...     section, 'fernet_key', Fernet.generate_key().decode())

Activate modules::

    >>> config = activate_modules('account_invoice_mx_cfdi')

Load the SAT catalogs shipped with the module::

    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')

Create Mexican company::

    >>> Party = Model.get('party.party')
    >>> company_party = Party(name='Escuela Kemper Urgate')
    >>> company_party.mx_regimen_fiscal = sat('c_RegimenFiscal', '601')
    >>> rfc = company_party.identifiers.new(type='mx_vat', code='EKU9003173C9')
    >>> company_party.save()
    >>> _ = create_company(party=company_party, currency='MXN')
    >>> company = get_company()
    >>> cer, key, password = create_test_csd()
    >>> company.mx_cfdi_enabled = True
    >>> company.mx_regimen_fiscal = sat('c_RegimenFiscal', '601')
    >>> company.mx_lugar_expedicion = sat('c_CodigoPostal', '42501')
    >>> company.mx_csd_certificate = cer
    >>> company.mx_csd_key = key
    >>> company.mx_csd_password = password
    >>> company.mx_pac = 'demo'
    >>> company.timezone = 'America/Mexico_City'
    >>> company.cancel_invoice_out = True
    >>> company.save()

Create chart, fiscal year and round taxes per line like the SAT::

    >>> _ = create_chart(company)
    >>> fiscalyear = set_fiscalyear_invoice_sequences(create_fiscalyear())
    >>> fiscalyear.click('create_period')
    >>> accounts = get_accounts()
    >>> AccountConfig = Model.get('account.configuration')
    >>> account_config = AccountConfig(1)
    >>> account_config.tax_rounding = 'line'
    >>> account_config.save()

Create IVA 16% and ISR retention 10%::

    >>> iva = create_tax(Decimal('.16'))
    >>> iva.name = iva.description = 'IVA 16%'
    >>> iva.mx_impuesto = sat('c_Impuesto', '002')
    >>> iva.save()
    >>> isr = create_tax(Decimal('-.10'))
    >>> isr.name = isr.description = 'Retención ISR 10%'
    >>> isr.mx_impuesto = sat('c_Impuesto', '001')
    >>> isr.save()

Create customer::

    >>> customer = Party(name='Universidad Robotica Española')
    >>> customer.mx_regimen_fiscal = sat('c_RegimenFiscal', '601')
    >>> customer.mx_uso_cfdi = sat('c_UsoCFDI', 'G03')
    >>> _ = customer.identifiers.new(type='mx_vat', code='URE180429TM6')
    >>> address, = customer.addresses
    >>> address.postal_code = '86991'
    >>> customer.save()

Create product::

    >>> ProductCategory = Model.get('product.category')
    >>> category = ProductCategory(name='Servicios', accounting=True)
    >>> category.account_revenue = accounts['revenue']
    >>> category.account_expense = accounts['expense']
    >>> category.customer_taxes.extend([iva, isr])
    >>> category.save()
    >>> ProductUom = Model.get('product.uom')
    >>> unit, = ProductUom.find([('name', '=', 'Unit')])
    >>> unit.mx_clave_unidad = sat('c_ClaveUnidad', 'E48')
    >>> unit.save()
    >>> ProductTemplate = Model.get('product.template')
    >>> template = ProductTemplate(name='Consultoría', type='service')
    >>> template.default_uom = unit
    >>> template.list_price = Decimal('500')
    >>> template.account_category = category
    >>> template.mx_clave_prod_serv = sat('c_ClaveProdServ', '80101507')
    >>> template.save()
    >>> product, = template.products

Helper to create invoices::

    >>> Invoice = Model.get('account.invoice')
    >>> def new_invoice(party, **values):
    ...     invoice = Invoice(type='out', party=party, **values)
    ...     line = invoice.lines.new()
    ...     line.product = product
    ...     line.quantity = 1
    ...     line.unit_price = Decimal('100')
    ...     invoice.save()
    ...     return invoice

Set the exchange rate::

    >>> usd = get_currency('USD')
    >>> mxn = company.currency
    >>> CurrencyRate = Model.get('currency.currency.rate')
    >>> CurrencyRate(
    ...     currency=mxn, date=dt.date.min, rate=Decimal('18.2345')).save()

Create the payment methods::

    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> Journal = Model.get('account.journal')
    >>> cash_journal, = Journal.find([('type', '=', 'cash')])
    >>> def create_method(name, currency=None):
    ...     method = PaymentMethod(name=name, journal=cash_journal)
    ...     method.credit_account = accounts['cash']
    ...     method.debit_account = accounts['cash']
    ...     method.mx_forma_pago = sat('c_FormaPago', '03')
    ...     method.mx_moneda_pago = currency
    ...     method.save()
    ...     return method
    >>> transfer = create_method('Transferencia')
    >>> pesos = create_method('Transferencia en pesos', mxn)

Helpers::

    >>> Pago = Model.get('mx.cfdi.pago')
    >>> ppd = sat('c_MetodoPago', 'PPD')
    >>> def pay(invoice, amount, method):
    ...     wizard = Wizard('account.invoice.pay', [invoice])
    ...     wizard.form.amount = Decimal(amount)
    ...     wizard.form.payment_method = method
    ...     wizard.execute('choice')
    ...     if wizard.form_state == 'ask':
    ...         wizard.form.type = 'partial'
    ...         wizard.execute('pay')
    ...     invoice.reload()
    >>> def draft():
    ...     pago, = Pago.find([('mx_cfdi_state', '=', None)])
    ...     return pago
    >>> def stamp(pago):
    ...     pago.click('mx_stamp')
    ...     assertEqual(pago.mx_cfdi_state, 'stamped')
    ...     return etree.fromstring(pago.mx_cfdi_xml)
    >>> def get(node, *names):
    ...     return [node.get(name) for name in names]

An invoice in dollars is paid in pesos::

    >>> invoice = new_invoice(customer, currency=usd, mx_metodo_pago=ppd)
    >>> invoice.click('post')
    >>> pay(invoice, '40.00', pesos)
    >>> pago = draft()
    >>> assertEqual(pago.currency, mxn)
    >>> pago.amount, pago.tipo_cambio
    (Decimal('729.38'), None)
    >>> document, = pago.documentos
    >>> document.amount, document.monto
    (Decimal('40.00'), Decimal('729.38'))
    >>> root = stamp(pago)
    >>> get(root.find('.//{*}Pago'), 'MonedaP', 'TipoCambioP', 'Monto')
    ['MXN', '1', '729.38']
    >>> get(root.find('.//{*}DoctoRelacionado'), 'MonedaDR', 'EquivalenciaDR',
    ...     'ImpSaldoAnt', 'ImpPagado', 'ImpSaldoInsoluto')
    ['USD', '0.0548410979', '106.00', '40.00', '66.00']
    >>> get(root.find('.//{*}Totales'), 'TotalRetencionesISR',
    ...     'TotalTrasladosBaseIVA16', 'TotalTrasladosImpuestoIVA16',
    ...     'MontoTotalPagos')
    ['68.81', '688.09', '110.10', '729.38']

The currency can be changed on the draft::

    >>> pay(invoice, '66.00', transfer)
    >>> pago = draft()
    >>> assertEqual(pago.currency, usd)
    >>> pago.amount, pago.tipo_cambio
    (Decimal('66.00'), Decimal('18.234545'))
    >>> pago.currency = mxn
    >>> pago.save()
    >>> pago.amount
    Decimal('1203.48')
    >>> pago.currency = usd
    >>> pago.save()
    >>> root = stamp(pago)
    >>> get(root.find('.//{*}Pago'), 'MonedaP', 'TipoCambioP', 'Monto')
    ['USD', '18.234545', '66.00']
    >>> root.find('.//{*}DoctoRelacionado').get('EquivalenciaDR')
    '1'

An invoice in pesos is paid to an account in dollars::

    >>> Account = Model.get('account.account')
    >>> Move = Model.get('account.move')
    >>> Period = Model.get('account.period')
    >>> cash_usd, = Account.duplicate([accounts['cash']])
    >>> cash_usd.name = 'Dólares'
    >>> cash_usd.second_currency = usd
    >>> cash_usd.save()
    >>> today = invoice.invoice_date
    >>> period = [p for p in fiscalyear.periods
    ...     if p.start_date <= today <= p.end_date][0]
    >>> def deposit(account, amount, second, invoices):
    ...     move = Move(period=period, journal=cash_journal, date=today)
    ...     line = move.lines.new()
    ...     line.account = account
    ...     line.debit = Decimal(amount)
    ...     if second:
    ...         line.second_currency = usd
    ...         line.amount_second_currency = Decimal(second)
    ...     for invoice, amount, second in invoices:
    ...         line = move.lines.new()
    ...         line.account = accounts['receivable']
    ...         line.party = customer
    ...         line.credit = Decimal(amount)
    ...         if second:
    ...             line.second_currency = usd
    ...             line.amount_second_currency = -Decimal(second)
    ...     move.click('post')
    ...     lines = [l for l in move.lines if l.credit]
    ...     for line, (invoice, _, _) in zip(
    ...             sorted(lines, key=lambda l: l.credit), invoices):
    ...         line.invoice_payment = invoice
    ...         line.save()

    >>> invoice = new_invoice(customer, mx_metodo_pago=ppd)
    >>> invoice.click('post')
    >>> deposit(cash_usd, '106.00', '5.81', [(invoice, '106.00', None)])
    >>> pago = draft()
    >>> assertEqual(pago.currency, usd)
    >>> pago.amount
    Decimal('5.81')
    >>> pago.forma_pago = sat('c_FormaPago', '03')
    >>> root = stamp(pago)
    >>> get(root.find('.//{*}Pago'), 'MonedaP', 'TipoCambioP', 'Monto')
    ['USD', '18.244406', '5.81']
    >>> get(root.find('.//{*}DoctoRelacionado'),
    ...     'MonedaDR', 'EquivalenciaDR', 'ImpPagado')
    ['MXN', '18.2444061962', '106.00']
    >>> root.find('.//{*}Totales').get('MontoTotalPagos')
    '106.00'

A deposit in pesos that pays invoices in both currencies::

    >>> in_pesos = new_invoice(customer, mx_metodo_pago=ppd)
    >>> in_pesos.click('post')
    >>> in_dollars = new_invoice(customer, currency=usd, mx_metodo_pago=ppd)
    >>> in_dollars.click('post')
    >>> deposit(accounts['cash'], '2038.86', None, [
    ...     (in_pesos, '106.00', None), (in_dollars, '1932.86', '106.00')])
    >>> pagos = Pago.find([('mx_cfdi_state', '=', None)])
    >>> sum(len(p.documentos) for p in pagos), {p.currency.code for p in pagos}
    (2, {'MXN'})
