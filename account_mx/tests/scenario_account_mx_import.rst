==========================
Account MX Import Scenario
==========================

Imports::

    >>> import datetime as dt
    >>> from decimal import Decimal

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import create_fiscalyear
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.modules.currency.tests.tools import get_currency
    >>> from trytond.tests.tools import activate_modules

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

Create the chart with its default values::

    >>> Template = Model.get('account.account.template')
    >>> template, = Template.find([
    ...         ('parent', '=', None),
    ...         ('name', 'like', 'Plan de cuentas de México%')])
    >>> create_chart = Wizard('account.create_chart')
    >>> create_chart.execute('account')
    >>> create_chart.form.account_template = template
    >>> create_chart.form.company = company
    >>> create_chart.execute('create_account')
    >>> create_chart.form.account_receivable.code
    '105.01.000'
    >>> create_chart.form.account_payable.code
    '201.01.000'
    >>> create_chart.execute('create_properties')

    >>> Account = Model.get('account.account')
    >>> def account(code):
    ...     found, = Account.find([('code', '=', code)])
    ...     return found

Helpers::

    >>> Country = Model.get('country.country')
    >>> Invoice = Model.get('account.invoice')
    >>> MoveLine = Model.get('account.move.line')
    >>> Tax = Model.get('account.tax')
    >>> TaxRule = Model.get('account.tax.rule')
    >>> Journal = Model.get('account.journal')
    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> journal, = Journal.find([('type', '=', 'cash')])
    >>> transfer = PaymentMethod(name='Transferencia', journal=journal)
    >>> transfer.credit_account = transfer.debit_account = account('102.01.000')
    >>> transfer.save()
    >>> def tax(name):
    ...     found, = Tax.find([('name', '=', name)])
    ...     return found
    >>> def rule(name):
    ...     found, = TaxRule.find([('name', 'like', name + '%')])
    ...     return found
    >>> def pay(invoice, date):
    ...     wizard = Wizard('account.invoice.pay', [invoice])
    ...     wizard.form.payment_method = transfer
    ...     wizard.form.date = date
    ...     wizard.execute('choice')
    ...     invoice.reload()
    >>> def balance(code):
    ...     lines = MoveLine.find([
    ...         ('account.code', '=', code), ('move.state', '=', 'posted')])
    ...     return sum(l.debit - l.credit for l in lines)
    >>> def diot(month):
    ...     wizard = Wizard('account.mx.diot')
    ...     wizard.form.anio = year
    ...     wizard.form.mes = str(month)
    ...     wizard.execute('generate')
    ...     return [line.split('|')
    ...         for line in wizard.form.archivo.decode('utf-8').split('\r\n')]
    >>> march, april, may, june = (dt.date(year, m, 10) for m in (3, 4, 5, 6))
    >>> usd = get_currency('USD')
    >>> CurrencyRate = Model.get('currency.currency.rate')
    >>> for month, rate in [(1, '18'), (4, '20')]:
    ...     CurrencyRate(
    ...         currency=company.currency, date=dt.date(year, month, 1),
    ...         rate=Decimal(rate)).save()

Create the suppliers::

    >>> usa = Country(name='United States', code='US', code3='USA')
    >>> usa.save()
    >>> def create_foreign(name, code, rule):
    ...     party = Party(name=name, mx_tipo_receptor='extranjero')
    ...     party.supplier_tax_rule = rule
    ...     _ = party.identifiers.new(type=None, code=code)
    ...     address, = party.addresses
    ...     address.country = usa
    ...     party.save()
    ...     return party
    >>> software = create_foreign(
    ...     'Software Inc', '11-1111111', rule('Importación de servicios'))
    >>> machines = create_foreign(
    ...     'Machines Inc', '22-2222222', rule('Importación de bienes'))
    >>> broker = Party(name='Agente aduanal', mx_diot_operacion='03')
    >>> _ = broker.identifiers.new(type='mx_vat', code='CACX7605101P8')
    >>> broker.save()

The VAT on services from abroad does not change what is paid::

    >>> invoice = Invoice(
    ...     type='in', party=software, invoice_date=march, currency=usd)
    >>> line = invoice.lines.new()
    >>> line.account = account('603.34.000')
    >>> [t.name for t in line.taxes]
    ['IVA 16% importación de servicios e intangibles']
    >>> line.description = 'Licencia'
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('100')
    >>> invoice.click('post')
    >>> sorted(t.amount for t in invoice.taxes)
    [Decimal('-16.00'), Decimal('16.00')]
    >>> invoice.total_amount
    Decimal('100.00')
    >>> balance('119.02.000'), balance('213.01.002')
    (Decimal('288.00'), Decimal('-288.00'))
    >>> balance('118.02.000'), balance('213.01.001')
    (0, 0)

When it is paid the VAT is due and creditable, at the rate of the payment::

    >>> pay(invoice, april)
    >>> invoice.state
    'paid'
    >>> balance('119.02.000'), balance('213.01.002')
    (Decimal('0.00'), Decimal('0.00'))
    >>> balance('118.02.000'), balance('213.01.001')
    (Decimal('320.00'), Decimal('-320.00'))
    >>> balance('702.01.000') + balance('701.01.000')
    Decimal('200.00')
    >>> row, = diot(4)
    >>> row[:7]
    ['05', '07', '', '11-1111111', 'Software Inc', 'USA', '']
    >>> [(i, v) for i, v in enumerate(row[7:-1], 7) if v]
    [(15, '2000'), (25, '320')]

The invoice of the goods has no VAT, so it is not reported::

    >>> invoice = Invoice(
    ...     type='in', party=machines, invoice_date=may, currency=usd)
    >>> line = invoice.lines.new()
    >>> line.account = account('502.01.000')
    >>> len(line.taxes)
    0
    >>> line.description = 'Máquina'
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('5000')
    >>> invoice.click('post')
    >>> pay(invoice, may)

The VAT is on the invoice of the customs broker::

    >>> invoice = Invoice(type='in', party=broker, invoice_date=may)
    >>> for code, amount, taxes in [
    ...         ('502.03.000', '5000', []),
    ...         ('601.73.000', '1000', ['IVA 16% compras'])]:
    ...     line = invoice.lines.new()
    ...     line.account = account(code)
    ...     line.description = code
    ...     line.quantity = 1
    ...     line.unit_price = Decimal(amount)
    ...     while line.taxes:
    ...         _ = line.taxes.pop()
    ...     line.taxes.extend([tax(n) for n in taxes])
    >>> vat = invoice.taxes.new()
    >>> vat.tax = tax('IVA 16% importación de bienes (pedimento)')
    >>> vat.mx_importacion
    True
    >>> vat.base = Decimal('105000')
    >>> vat.amount
    Decimal('16800.00')
    >>> vat.mx_pedimento = '123'
    >>> invoice.save()
    Traceback (most recent call last):
        ...
    trytond.modules.account_mx.diot.PedimentoError: ...
    >>> vat.mx_pedimento = '21 47 3807 8003832'
    >>> vat.mx_pedimento
    '21  47  3807  8003832'

It needs the supplier of the goods::

    >>> invoice.click('post')
    Traceback (most recent call last):
        ...
    trytond.modules.account_mx.diot.DiotError: ...
    >>> invoice.reload()
    >>> invoice.state
    'draft'
    >>> vat, = [t for t in invoice.taxes if t.manual]
    >>> vat.mx_tercero = machines
    >>> invoice.click('post')
    >>> invoice.total_amount
    Decimal('22960.00')
    >>> pay(invoice, may)
    >>> balance('119.02.000'), balance('118.02.000')
    (Decimal('0.00'), Decimal('17120.00'))
    >>> national, foreign = diot(5)
    >>> national[:3]
    ['04', '03', 'CACX7605101P8']
    >>> [(i, v) for i, v in enumerate(national[7:-1], 7) if v]
    [(11, '1000'), (21, '160')]
    >>> foreign[:6]
    ['05', '07', '', '22-2222222', 'Machines Inc', 'USA']
    >>> [(i, v) for i, v in enumerate(foreign[7:-1], 7) if v]
    [(13, '105000'), (23, '16800')]

A credit note keeps the supplier of the goods::

    >>> credit = Wizard('account.invoice.credit', [invoice])
    >>> credit.form.with_refund = False
    >>> credit.execute('credit')
    >>> credit_note, = Invoice.find([('state', '=', 'draft')])
    >>> vat, = [t for t in credit_note.taxes if t.manual]
    >>> vat.mx_tercero == machines, vat.mx_pedimento, vat.amount
    (True, '21  47  3807  8003832', Decimal('-16800.00'))

Exempt imports, and virtual transfers between companies in Mexico::

    >>> def create_invoice(party, name, amount):
    ...     invoice = Invoice(type='in', party=party, invoice_date=june)
    ...     line = invoice.lines.new()
    ...     line.account = account('502.01.000')
    ...     line.description = name
    ...     line.quantity = 1
    ...     line.unit_price = Decimal(amount)
    ...     while line.taxes:
    ...         _ = line.taxes.pop()
    ...     line.taxes.append(tax(name))
    ...     invoice.click('post')
    ...     pay(invoice, june)
    >>> create_invoice(machines, 'IVA exento importación', '300')
    >>> maquila = Party(name='Maquiladora', mx_diot_operacion='08')
    >>> _ = maquila.identifiers.new(type='mx_vat', code='AAA010101AAA')
    >>> maquila.save()
    >>> create_invoice(
    ...     maquila, 'IVA 16% importación de bienes (pedimento)', '1000')
    >>> national, foreign = diot(6)
    >>> national[:3], national[13], national[23]
    (['04', '08', 'AAA010101AAA'], '1000', '160')
    >>> foreign[:2], foreign[48]
    (['05', '07'], '300')
