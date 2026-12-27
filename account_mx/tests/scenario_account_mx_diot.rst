========================
Account MX DIOT Scenario
========================

Imports::

    >>> import datetime as dt
    >>> from decimal import Decimal

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import create_fiscalyear
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.tests.tools import activate_modules, assertEqual

    >>> year = dt.date.today().year

Activate modules::

    >>> config = activate_modules('account_mx')

Load the SAT catalogs::

    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')

Create Mexican company and fiscal year::

    >>> Party = Model.get('party.party')
    >>> company_party = Party(name='Escuela Kemper Urgate')
    >>> _ = company_party.identifiers.new(type='mx_vat', code='EKU9003173C9')
    >>> company_party.save()
    >>> _ = create_company(party=company_party, currency='MXN')
    >>> company = get_company()
    >>> fiscalyear = set_fiscalyear_invoice_sequences(create_fiscalyear(
    ...     today=(dt.date(year, 1, 1), dt.date(year, 12, 31))))
    >>> fiscalyear.click('create_period')

Create the chart::

    >>> Template = Model.get('account.account.template')
    >>> template, = Template.find([
    ...         ('parent', '=', None),
    ...         ('name', 'like', 'Plan de cuentas de México%')])
    >>> create_chart = Wizard('account.create_chart')
    >>> create_chart.execute('account')
    >>> create_chart.form.account_template = template
    >>> create_chart.form.company = company
    >>> create_chart.execute('create_account')
    >>> create_chart.execute('create_properties')

The taxes have their concept::

    >>> Tax = Model.get('account.tax')
    >>> def tax(name):
    ...     found, = Tax.find([('name', '=', name)])
    ...     return found
    >>> tax('IVA 16% compras').mx_diot
    'iva16'
    >>> tax('IVA 16% compras').mx_diot_acreditamiento
    'gravadas'
    >>> tax('Retención IVA 2/3 a proveedores').mx_diot
    'retenido'
    >>> tax('IVA 16% ventas').mx_diot

Create the suppliers::

    >>> Country = Model.get('country.country')
    >>> usa = Country(name='United States', code='US', code3='USA')
    >>> usa.save()
    >>> def create_party(name, code=None, type='mx_vat', **values):
    ...     party = Party(name=name, **values)
    ...     if code:
    ...         _ = party.identifiers.new(type=type, code=code)
    ...     party.save()
    ...     return party
    >>> goods = create_party(
    ...     'Bienes', 'AAA010101AAA', mx_diot_operacion='02')
    >>> fees = create_party(
    ...     'Honorarios', 'CACX7605101P8', mx_diot_operacion='03')
    >>> other = create_party('Otro', 'XAXX010101000')
    >>> foreign = create_party(
    ...     'Foreign Inc', '12-3456789', None, mx_tipo_receptor='extranjero')
    >>> without = create_party('Sin RFC')

Helpers::

    >>> Account = Model.get('account.account')
    >>> Invoice = Model.get('account.invoice')
    >>> Journal = Model.get('account.journal')
    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> journal, = Journal.find([('type', '=', 'cash')])
    >>> bank, = Account.find([('code', '=', '102.01.000')])
    >>> expense, = Account.find([('code', '=', '601.84.000')])
    >>> transfer = PaymentMethod(name='Transferencia', journal=journal)
    >>> transfer.credit_account = transfer.debit_account = bank
    >>> transfer.save()
    >>> def create_invoice(party, amounts, date):
    ...     invoice = Invoice(type='in', party=party, invoice_date=date)
    ...     for amount, names in amounts:
    ...         line = invoice.lines.new()
    ...         line.account = expense
    ...         line.description = 'Compra'
    ...         line.quantity = 1 if amount > 0 else -1
    ...         line.unit_price = Decimal(abs(amount))
    ...         while line.taxes:
    ...             _ = line.taxes.pop()
    ...         line.taxes.extend([tax(n) for n in names])
    ...     invoice.click('post')
    ...     return invoice
    >>> def pay(invoice, date, amount=None):
    ...     wizard = Wizard('account.invoice.pay', [invoice])
    ...     if amount:
    ...         wizard.form.amount = Decimal(amount)
    ...     wizard.form.payment_method = transfer
    ...     wizard.form.date = date
    ...     wizard.execute('choice')
    ...     if wizard.form_state == 'ask':
    ...         wizard.form.type = 'partial'
    ...         wizard.execute('pay')
    ...     invoice.reload()
    >>> march, april, may = (dt.date(year, m, 10) for m in (3, 4, 5))
    >>> def diot(month, **values):
    ...     wizard = Wizard('account.mx.diot')
    ...     wizard.form.anio = year
    ...     wizard.form.mes = str(month)
    ...     for name, value in values.items():
    ...         setattr(wizard.form, name, value)
    ...     wizard.execute('generate')
    ...     return wizard.form
    >>> def rows(form):
    ...     return [line.split('|')
    ...         for line in form.archivo.decode('utf-8').split('\r\n')]

Only what was paid is reported, in the month of the payment::

    >>> invoice = create_invoice(goods, [
    ...     (1000, ['IVA 16% compras']),
    ...     (200, ['IVA 0% compras']),
    ...     (100, ['IVA exento compras'])], march)
    >>> diot(3)
    Traceback (most recent call last):
        ...
    trytond.modules.account_mx.diot.DiotError: ...
    >>> pay(invoice, april, 730)
    >>> pay(invoice, may)
    >>> invoice = create_invoice(fees, [(1000, [
    ...     'IVA 16% compras', 'Retención IVA 2/3 a proveedores'])], march)
    >>> pay(invoice, april)

    >>> form = diot(4)
    >>> form.nombre == 'DIOT_EKU9003173C9_%s04.txt' % year
    True
    >>> form.avisos
    ''
    >>> first, second = rows(form)
    >>> len(first), len(second)
    (54, 54)
    >>> first[:7]
    ['04', '02', 'AAA010101AAA', '', '', '', '']
    >>> first[11], first[12], first[21], first[-1]
    ('500', '', '80', '01')
    >>> first[49], first[50]
    ('50', '100')
    >>> second[1], second[11], second[21], second[47]
    ('03', '1000', '160', '107')
    >>> [(r.tercero, r.valor, r.acreditable, r.retenido)
    ...     for r in form.renglones]
    [('Bienes', 500, 80, 0), ('Honorarios', 1000, 160, 107)]

    >>> row, = rows(diot(5))
    >>> row[11], row[21]
    ('500', '80')

A credit note is reported as a return, and the VAT is net::

    >>> invoice = create_invoice(goods, [(1000, ['IVA 16% compras'])], may)
    >>> pay(invoice, may)
    >>> credit = create_invoice(goods, [(-300, ['IVA 16% compras'])], may)
    >>> pay(credit, may)
    >>> row, = rows(diot(5))
    >>> row[11], row[12], row[21]
    ('1500', '300', '192')

The returns that exceed the payments of the month raise a warning::

    >>> june = dt.date(year, 6, 10)
    >>> credit = create_invoice(goods, [(-100, ['IVA 16% compras'])], june)
    >>> pay(credit, june)
    >>> invoice = create_invoice(other, [(50, ['IVA 16% compras'])], june)
    >>> pay(invoice, june)
    >>> form = diot(6)
    >>> 'Bienes' in form.avisos and '100' in form.avisos
    True
    >>> row, = rows(form)
    >>> row[:3], row[11], row[21]
    (['15', '87', 'XAXX010101000'], '50', '8')

The data of the suppliers must be complete::

    >>> july = dt.date(year, 7, 10)
    >>> invoice = create_invoice(foreign, [(100, ['IVA 0% compras'])], july)
    >>> pay(invoice, july)
    >>> diot(7)
    Traceback (most recent call last):
        ...
    trytond.modules.account_mx.diot.DiotError: ...
    >>> address, = foreign.addresses
    >>> address.country = usa
    >>> address.save()
    >>> invoice.reload()
    >>> invoice.mx_diot_operacion = '07'
    >>> invoice.save()
    >>> row, = rows(diot(7))
    >>> row[:7]
    ['05', '07', '', '12-3456789', 'Foreign Inc', 'USA', '']

    >>> invoice = create_invoice(without, [(100, ['IVA 0% compras'])], july)
    >>> pay(invoice, july)
    >>> diot(7)
    Traceback (most recent call last):
        ...
    trytond.modules.account_mx.diot.DiotError: ...
    >>> _ = without.identifiers.new(type='mx_vat', code='EKU9003173C9')
    >>> without.save()
    >>> form = diot(7)
    >>> 'Sin RFC' in form.avisos
    True
    >>> [r[1] for r in rows(form)]
    ['85', '07']

The VAT credited in proportion is split::

    >>> vat = tax('IVA 16% compras')
    >>> vat.mx_diot_acreditamiento = 'proporcion'
    >>> vat.save()
    >>> diot(4)
    Traceback (most recent call last):
        ...
    trytond.modules.account_mx.diot.DiotError: ...
    >>> form = diot(4, proporcion=Decimal('0.6'))
    >>> _, row = rows(form)
    >>> row[21], row[22], row[35]
    ('', '96', '64')
