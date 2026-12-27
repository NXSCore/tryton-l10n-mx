================================
Account MX Aged Balance Scenario
================================

Imports::

    >>> import datetime as dt
    >>> import io
    >>> from decimal import Decimal

    >>> from openpyxl import load_workbook
    >>> from proteus import Model, Report, Wizard
    >>> from trytond.modules.account.tests.tools import create_fiscalyear
    >>> from trytond.modules.account_invoice.exceptions import (
    ...     InvoicePaymentTermDateWarning)
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.modules.currency.tests.tools import get_currency
    >>> from trytond.tests.tools import activate_modules, assertEqual

    >>> year = dt.date.today().year - 1

Activate modules::

    >>> config = activate_modules(['account_mx', 'account_mx_reports'])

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

    >>> AgedBalance = Model.get('account.mx.aged_balance')
    >>> Invoice = Model.get('account.invoice')
    >>> Journal = Model.get('account.journal')
    >>> Move = Model.get('account.move')
    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> Period = Model.get('account.period')
    >>> Term = Model.get('account.invoice.payment_term')
    >>> Warning_ = Model.get('res.user.warning')
    >>> cash, = Journal.find([('type', '=', 'cash')])
    >>> transfer = PaymentMethod(name='Transferencia', journal=cash)
    >>> transfer.credit_account = transfer.debit_account = account('102.01.000')
    >>> transfer.save()
    >>> def create_term(name, *days):
    ...     term = Term(name=name)
    ...     for i, day in enumerate(days, 1):
    ...         line = term.lines.new()
    ...         if i < len(days):
    ...             line.type = 'percent_on_total'
    ...             line.ratio = Decimal('0.5')
    ...         line.relativedeltas.new(days=day)
    ...     term.save()
    ...     return term
    >>> cash_term = create_term('Contado', 0)
    >>> two_terms = create_term('30 y 60 días', 30, 60)
    >>> def create_party(name):
    ...     party = Party(name=name)
    ...     party.save()
    ...     return party
    >>> north, south, supplier = map(
    ...     create_party, ['Norte', 'Sur', 'Proveedor'])
    >>> def create_invoice(
    ...         type, party, amount, date, term=cash_term, currency=None):
    ...     invoice = Invoice(type=type, party=party, invoice_date=date)
    ...     invoice.payment_term = term
    ...     if currency:
    ...         invoice.currency = currency
    ...     line = invoice.lines.new()
    ...     line.account = account(
    ...         '401.01.000' if type == 'out' else '603.01.000')
    ...     line.description = 'Servicio'
    ...     line.quantity = 1
    ...     line.unit_price = Decimal(amount)
    ...     while line.taxes:
    ...         _ = line.taxes.pop()
    ...     try:
    ...         invoice.click('post')
    ...     except InvoicePaymentTermDateWarning as warning:
    ...         _, (key, *_) = warning.args
    ...         Warning_(user=config.user, name=key).save()
    ...         invoice.click('post')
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
    >>> FIELDS = ['not_due', 'term1', 'term2', 'term3', 'term4', 'balance']
    >>> def aged(date, type='customer', **context):
    ...     with config.set_context(
    ...             company=company.id, to_date=date, type=type, **context):
    ...         return [
    ...             (r.party.name, r.days, [int(getattr(r, n)) for n in FIELDS])
    ...             for r in AgedBalance.find([])]
    >>> january = dt.date(year, 1, 10)
    >>> days = lambda n: january + dt.timedelta(n)

An invoice with two due dates::

    >>> invoice = create_invoice('out', north, '1000', january, two_terms)
    >>> aged(days(30))
    [('Norte', 0, [1000, 0, 0, 0, 0, 1000])]
    >>> aged(days(31))
    [('Norte', 1, [500, 500, 0, 0, 0, 1000])]
    >>> aged(days(60))
    [('Norte', 30, [500, 500, 0, 0, 0, 1000])]
    >>> aged(days(61))
    [('Norte', 31, [0, 500, 500, 0, 0, 1000])]
    >>> aged(days(121))
    [('Norte', 91, [0, 0, 0, 500, 500, 1000])]
    >>> aged(january - dt.timedelta(1))
    []

A partial payment settles first the oldest due date::

    >>> pay(invoice, '600', days(40))
    >>> aged(days(39))
    [('Norte', 9, [500, 500, 0, 0, 0, 1000])]
    >>> aged(days(40))
    [('Norte', 0, [400, 0, 0, 0, 0, 400])]
    >>> aged(days(65))
    [('Norte', 5, [0, 400, 0, 0, 0, 400])]

The balance at a date before the last payment does not change::

    >>> pay(invoice, '400', days(70))
    >>> invoice.state
    'paid'
    >>> aged(days(65))
    [('Norte', 5, [0, 400, 0, 0, 0, 400])]
    >>> aged(days(70))
    []

An invoice in dollars::

    >>> Rate = Model.get('currency.currency.rate')
    >>> usd = get_currency('USD')
    >>> Rate(currency=company.currency, date=dt.date.min,
    ...     rate=Decimal('20')).save()
    >>> invoice = create_invoice('out', south, '100', days(100), currency=usd)
    >>> date = days(110)
    >>> aged(date)
    [('Sur', 10, [0, 2000, 0, 0, 0, 2000])]
    >>> with config.set_context(
    ...         company=company.id, to_date=date, type='customer'):
    ...     record, = AgedBalance.find([])
    ...     opened = Wizard('account.mx.aged_balance.open', [record])
    ...     len(opened.actions)
    1
    >>> assertEqual(record.invoice, invoice)
    >>> assertEqual(record.original_currency, usd)
    >>> record.original_balance
    Decimal('100.00')
    >>> assertEqual(record.date, days(100))
    >>> assertEqual(record.due_date, days(100))

An advance without invoice is a credit that is not overdue::

    >>> move = Move(journal=cash, date=days(105))
    >>> move.period, = Period.find([
    ...     ('start_date', '<=', move.date), ('end_date', '>=', move.date),
    ...     ('type', '=', 'standard')])
    >>> line = move.lines.new(
    ...     account=account('102.01.000'), debit=Decimal(300))
    >>> line = move.lines.new(
    ...     account=account('105.01.000'), party=north, credit=Decimal(300))
    >>> move.save()
    >>> aged(date)
    [('Sur', 10, [0, 2000, 0, 0, 0, 2000])]
    >>> len(aged(date, posted=False))
    2
    >>> move.click('post')
    >>> aged(date)
    [('Norte', None, [-300, 0, 0, 0, 0, -300]), ('Sur', 10, [0, 2000, 0, 0, 0, 2000])]
    >>> aged(date, party=north.id)
    [('Norte', None, [-300, 0, 0, 0, 0, -300])]

A cancelled invoice is not shown, even before its due date::

    >>> company.cancel_invoice_out = True
    >>> company.save()
    >>> invoice = create_invoice('out', south, '50', days(100), two_terms)
    >>> len(aged(date))
    3
    >>> invoice.click('cancel')
    >>> invoice.state
    'cancelled'
    >>> aged(date) == [
    ...     ('Norte', None, [-300, 0, 0, 0, 0, -300]),
    ...     ('Sur', 10, [0, 2000, 0, 0, 0, 2000])]
    True

The debts to suppliers are positive::

    >>> _ = create_invoice('in', supplier, '800', january)
    >>> aged(date, 'supplier')
    [('Proveedor', 110, [0, 0, 0, 0, 800, 800])]

Print the reports::

    >>> def print_(name, **context):
    ...     with config.set_context(
    ...             company=company.id, to_date=date, **context):
    ...         return Report(name).execute(AgedBalance.find([]))
    >>> for type in ['customer', 'supplier']:
    ...     for detail in [True, False]:
    ...         extension, content, _, _ = print_(
    ...             'account.mx.aged_balance', type=type, detail=detail)
    ...         print(extension, content[:4])
    pdf b'%PDF'
    pdf b'%PDF'
    pdf b'%PDF'
    pdf b'%PDF'
    >>> def rows(**context):
    ...     _, content, _, _ = print_('account.mx.aged_balance.xlsx', **context)
    ...     sheet = load_workbook(io.BytesIO(content)).active
    ...     return list(sheet.iter_rows(min_row=7, values_only=True))
    >>> for row in rows(type='customer', detail=False):
    ...     print(row)
    ('Norte', -300, 0, 0, 0, 0, -300)
    ('Sur', 0, 2000, 0, 0, 0, 2000)
    ('Total', -300, 2000, 0, 0, 0, 1700)
    ('Balance of the Accounts', None, None, None, None, None, 1700)
    ('Difference', None, None, None, None, None, 0)
    >>> detail = rows(type='customer', detail=True)
    >>> detail[1][0], detail[1][4:7], detail[1][-1]
    ('Sur', (10, 'USD', 100), 2000)
