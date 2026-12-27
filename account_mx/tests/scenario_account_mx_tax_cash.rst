============================
Account MX Tax Cash Scenario
============================

Imports::

    >>> import datetime as dt
    >>> from decimal import Decimal

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import create_fiscalyear
    >>> from trytond.modules.account_invoice.exceptions import (
    ...     CancelInvoiceMoveWarning)
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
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
    ...     invoice = Invoice(type=type, party=party, invoice_date=date)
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
    ...     return [(r.date.month, r.tax.description, r.base, r.amount)
    ...         for r in TaxCash.find([('invoice', '=', invoice.id)],
    ...             order=[('date', 'ASC'), ('id', 'ASC')])]
    >>> march, april, may = (dt.date(year, m, 10) for m in (3, 4, 5))

The VAT of a customer invoice is transferred as it is collected::

    >>> invoice = create_invoice('out', '401.01.000', '1000', march)
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('-160.00'), 0)
    >>> cash(invoice)
    []
    >>> pay(invoice, '333.33', april)
    >>> cash(invoice)
    [(4, 'IVA 16%', Decimal('287.35'), Decimal('45.98'))]
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('-114.02'), Decimal('-45.98'))
    >>> pay(invoice, '826.67', may)
    >>> invoice.state
    'paid'
    >>> cash(invoice) == [
    ...     (4, 'IVA 16%', Decimal('287.35'), Decimal('45.98')),
    ...     (5, 'IVA 16%', Decimal('712.65'), Decimal('114.02'))]
    True
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('0.00'), Decimal('-160.00'))
    >>> record = TaxCash.find([('invoice', '=', invoice.id)])[0]
    >>> record.move.state, record.move.journal.code
    ('posted', 'IMP')
    >>> record.move.origin == invoice
    True

Processing again changes nothing::

    >>> invoice.click('process')
    >>> len(cash(invoice))
    2

Cancelling a payment reverts its transfer::

    >>> payment = [l for l in invoice.payment_lines
    ...     if l.credit == Decimal('826.67')][0]
    >>> payment.reconciliation.delete()
    >>> UserWarning_ = Model.get('res.user.warning')
    >>> cancel = Wizard('account.move.cancel', [payment.move])
    >>> try:
    ...     cancel.execute('cancel')
    ... except CancelInvoiceMoveWarning as warning:
    ...     _, (key, *_) = warning.args
    ...     UserWarning_(user=config.user, name=key).save()
    ...     cancel.execute('cancel')
    >>> invoice.reload()
    >>> invoice.state
    'posted'
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('-114.02'), Decimal('-45.98'))
    >>> payment.reload()
    >>> payment.invoice_payment = None
    >>> payment.save()
    >>> balance('208.01.000')
    Decimal('-45.98')
    >>> invoice.reload()
    >>> pay(invoice, '826.67', may)
    >>> balance('209.01.000'), balance('208.01.000')
    (Decimal('0.00'), Decimal('-160.00'))

A supplier invoice with withholdings::

    >>> invoice = create_invoice('in', '603.34.000', '1000', march)
    >>> invoice.total_amount
    Decimal('953.33')
    >>> balance('119.01.000'), balance('216.10.002')
    (Decimal('160.00'), Decimal('-106.67'))
    >>> pay(invoice, '953.33', april)
    >>> balance('119.01.000'), balance('118.01.000')
    (Decimal('0.00'), Decimal('160.00'))
    >>> balance('216.10.002'), balance('216.10.001'), balance('216.04.000')
    (Decimal('0.00'), Decimal('-106.67'), Decimal('-100.00'))
    >>> len(cash(invoice))
    3

Exempt and 0% sales only record their base::

    >>> invoice = create_invoice('out', '401.04.000', '50', march)
    >>> pay(invoice, '50', april)
    >>> cash(invoice)
    [(4, 'IVA 0%', Decimal('50.00'), Decimal('0.00'))]

A credit note offsets the invoice without leaving collected VAT::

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

Neither does cancelling an invoice that was never paid::

    >>> company.cancel_invoice_out = True
    >>> company.save()
    >>> invoice = create_invoice('out', '401.01.000', '100', april)
    >>> invoice.click('cancel')
    >>> invoice.state, cash(invoice)
    ('cancelled', [])
    >>> balance('208.01.000') == before
    True

IEPS is part of the base of the VAT::

    >>> ieps, = Tax.find([
    ...     ('name', '=', 'IEPS 8% ventas (alimentos no básicos)'),
    ...     ('active', '=', False)])
    >>> ieps.active = True
    >>> ieps.save()
    >>> invoice = create_invoice(
    ...     'out', '401.01.000', '100', april, [ieps.name, 'IVA 16% ventas'])
    >>> sorted((t.base, t.amount) for t in invoice.taxes) == [
    ...     (Decimal('100.00'), Decimal('8.00')),
    ...     (Decimal('108.00'), Decimal('17.28'))]
    True

Summary to declare the taxes of April::

    >>> Summary = Model.get('account.mx.tax_cash.summary')
    >>> with config.set_context(
    ...         company=company.id,
    ...         from_date=dt.date(year, 4, 1), to_date=dt.date(year, 4, 30)):
    ...     summary = {(s.type, s.tax.name): (s.base, s.amount)
    ...         for s in Summary.find([])}
    >>> summary['out', 'IVA 16% ventas']
    (Decimal('287.35'), Decimal('45.98'))
    >>> summary['in', 'IVA 16% compras']
    (Decimal('1000.00'), Decimal('160.00'))
    >>> summary['out', 'IVA 0% ventas']
    (Decimal('50.00'), Decimal('0.00'))

The journal of the taxes can be written again with its same type, as an update
does, but not with another::

    >>> tax_journal, = Journal.find([('code', '=', 'IMP')])
    >>> tax_journal.type = 'cash'
    >>> tax_journal.save()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> tax_journal.type = 'general'
    >>> tax_journal.name = 'Impuestos'
    >>> tax_journal.save()
    >>> tax_journal.name
    'Impuestos'
