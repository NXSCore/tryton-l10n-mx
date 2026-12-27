=============================================
Account MX Tax Cash Foreign Currency Scenario
=============================================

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

    >>> Invoice = Model.get('account.invoice')
    >>> Move = Model.get('account.move')
    >>> MoveLine = Model.get('account.move.line')
    >>> Tax = Model.get('account.tax')
    >>> TaxCash = Model.get('account.mx.tax_cash')
    >>> Journal = Model.get('account.journal')
    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> journal, = Journal.find([('type', '=', 'cash')])
    >>> transfer = PaymentMethod(name='Transferencia', journal=journal)
    >>> transfer.credit_account = transfer.debit_account = account('102.01.000')
    >>> transfer.save()
    >>> party = Party(name='Tercero')
    >>> party.save()
    >>> def create_invoice(type, code, amount, date, taxes=None):
    ...     invoice = Invoice(
    ...         type=type, party=party, invoice_date=date, currency=usd)
    ...     line = invoice.lines.new()
    ...     line.account = account(code)
    ...     line.description = 'Servicio'
    ...     line.quantity = 1
    ...     line.unit_price = Decimal(amount)
    ...     if taxes:
    ...         while line.taxes:
    ...             _ = line.taxes.pop()
    ...         line.taxes.extend(Tax.find([('name', 'in', taxes)]))
    ...     invoice.click('post')
    ...     return invoice
    >>> def pay(invoice, amount, date):
    ...     wizard = Wizard('account.invoice.pay', [invoice])
    ...     wizard.form.amount = Decimal(amount)
    ...     wizard.form.payment_method = transfer
    ...     wizard.form.date = date
    ...     wizard.execute('choice')
    ...     if wizard.form_state == 'ask':
    ...         wizard.form.type = 'partial'
    ...         wizard.execute('pay')
    ...     invoice.reload()
    >>> def balance(code):
    ...     lines = MoveLine.find([
    ...         ('account.code', '=', code), ('move.state', '=', 'posted')])
    ...     return sum(l.debit - l.credit for l in lines)
    >>> def cash(invoice):
    ...     return [(r.date.month, r.base, r.amount, r.invoice_amount)
    ...         for r in TaxCash.find([('invoice', '=', invoice.id)],
    ...             order=[('date', 'ASC'), ('id', 'ASC')])]
    >>> def exchange():
    ...     return balance('702.01.000'), balance('701.01.000')
    >>> march, april, may = (dt.date(year, m, 10) for m in (3, 4, 5))

The exchange rate changes each month::

    >>> usd = get_currency('USD')
    >>> CurrencyRate = Model.get('currency.currency.rate')
    >>> for month, rate in [(1, '18'), (4, '20'), (5, '17')]:
    ...     CurrencyRate(
    ...         currency=company.currency, date=dt.date(year, month, 1),
    ...         rate=Decimal(rate)).save()

The VAT collected is at the rate of each payment::

    >>> invoice = create_invoice('out', '401.01.000', '100', march)
    >>> balance('209.01.000')
    Decimal('-288.00')
    >>> pay(invoice, '58', april)
    >>> cash(invoice)
    [(4, Decimal('1000.00'), Decimal('160.00'), Decimal('144.00'))]
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('-144.00'), Decimal('-160.00'))
    >>> exchange()
    (Decimal('16.00'), 0)
    >>> pay(invoice, '58', may)
    >>> invoice.state
    'paid'
    >>> cash(invoice)[1]
    (5, Decimal('850.00'), Decimal('136.00'), Decimal('144.00'))
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('0.00'), Decimal('-296.00'))

The net exchange gain is only that of the base, 50 * 2 - 50 * 1::

    >>> sum(exchange())
    Decimal('-50.00')

Processing again changes nothing::

    >>> invoice.click('process')
    >>> len(cash(invoice))
    2

The VAT and the withholdings of a supplier invoice::

    >>> gain, loss = exchange()
    >>> invoice = create_invoice('in', '603.34.000', '100', march)
    >>> pay(invoice, invoice.total_amount, april)
    >>> invoice.state
    'paid'
    >>> balance('119.01.000'), balance('118.01.000')
    (Decimal('0.00'), Decimal('320.00'))
    >>> balance('216.10.002'), balance('216.10.001'), balance('216.04.000')
    (Decimal('0.00'), Decimal('-213.40'), Decimal('-200.00'))
    >>> new_gain, new_loss = exchange()
    >>> new_gain - gain + new_loss - loss
    Decimal('200.00')

A credit note at another rate leaves no VAT::

    >>> before = balance('208.01.000')
    >>> invoice = create_invoice('out', '401.01.000', '100', march)
    >>> credit = Wizard('account.invoice.credit', [invoice])
    >>> credit.form.with_refund = True
    >>> credit.form.invoice_date = april
    >>> credit.execute('credit')
    >>> invoice.reload()
    >>> invoice.state
    'cancelled'
    >>> balance('208.01.000') == before
    True
    >>> balance('209.01.000')
    Decimal('0.00')
