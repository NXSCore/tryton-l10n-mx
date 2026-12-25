===========================
Account MX Reports Scenario
===========================

Imports::

    >>> import datetime as dt
    >>> import io
    >>> from decimal import Decimal

    >>> from openpyxl import load_workbook
    >>> from proteus import Model, Report, Wizard
    >>> from trytond.modules.account.tests.tools import create_fiscalyear
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.tests.tools import activate_modules

    >>> year = dt.date.today().year

Activate modules::

    >>> config = activate_modules(
    ...     ['account_mx', 'account_mx_reports'])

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

    >>> Journal = Model.get('account.journal')
    >>> Move = Model.get('account.move')
    >>> Period = Model.get('account.period')
    >>> Line = Model.get('account.mx.statement.line')
    >>> Statement = Model.get('account.mx.statement')
    >>> TrialBalance = Model.get('account.mx.trial_balance')
    >>> journal, = Journal.find([('code', '=', 'MISC')])
    >>> party = Party(name='Partner')
    >>> party.save()
    >>> def post(date, *lines, journal=journal):
    ...     move = Move(journal=journal, date=date)
    ...     move.period, = Period.find([
    ...         ('start_date', '<=', date), ('end_date', '>=', date),
    ...         ('type', '=', 'standard')])
    ...     for code, amount in lines:
    ...         line = move.lines.new()
    ...         line.account = account(code)
    ...         if line.account.party_required:
    ...             line.party = party
    ...         line.debit = Decimal(max(amount, 0))
    ...         line.credit = Decimal(max(-amount, 0))
    ...     move.save()
    ...     move.click('post')
    >>> def statement_context(kind, month_from, month_to, **context):
    ...     statement, = Statement.find([('kind', '=', kind)])
    ...     return dict(
    ...         company=company.id, statement=statement.id, posted=True,
    ...         from_date=dt.date(year, month_from, 1),
    ...         to_date=(dt.date(year, month_to, 28)
    ...             + dt.timedelta(4)).replace(day=1) - dt.timedelta(1),
    ...         **context)
    >>> def amounts(kind, month_from=1, month_to=12, field='amount'):
    ...     context = statement_context(kind, month_from, month_to)
    ...     with config.set_context(**context):
    ...         ids = [l.id for l in Line.find([
    ...             ('statement', '=', context['statement']),
    ...             ('type', '!=', 'title')])]
    ...         rows = config.get_proxy(Line.__name__).read(
    ...             ids, ['code', field], config.context)
    ...         return {r['code']: r[field] for r in rows}
    >>> def show(values, *codes):
    ...     return [int(values[c]) for c in codes]

Moves of the year::

    >>> day = lambda month: dt.date(year, month, 15)
    >>> post(day(1), ('102.01.000', 100000), ('301.01.000', -100000))
    >>> post(day(2), ('153.01.000', 24000), ('102.01.000', -24000))
    >>> post(day(2), ('115.01.000', 30000), ('118.01.000', 4800),
    ...     ('201.01.000', -34800))
    >>> post(day(3), ('105.01.000', 58000), ('401.01.000', -50000),
    ...     ('208.01.000', -8000))
    >>> post(day(3), ('501.01.000', 20000), ('115.01.000', -20000))
    >>> post(day(4), ('102.01.000', 40000), ('105.01.000', -40000))
    >>> post(day(4), ('201.01.000', 10000), ('102.01.000', -10000))
    >>> post(day(5), ('603.01.000', 6000), ('102.01.000', -6000))
    >>> post(day(6), ('613.02.000', 1000), ('171.02.000', -1000))
    >>> post(day(7), ('102.01.000', 15000), ('252.01.000', -15000))
    >>> post(day(8), ('701.04.000', 500), ('102.01.000', -500))
    >>> post(day(9), ('611.01.000', 6750), ('213.03.000', -6750))

The statement of comprehensive income::

    >>> income = amounts('income')
    >>> show(income, 'NREV', 'GP', 'OPEX', 'OP', 'FIN', 'PBT', 'NP', 'CI')
    [50000, 30000, 7000, 23000, -500, 22500, 15750, 15750]
    >>> income['UNC']
    Decimal('0.00')
    >>> amounts('income', field='percentage')['GP']
    Decimal('0.6000')
    >>> show(amounts('income', 3, 3), 'NREV', 'NP')
    [50000, 30000]

The statement of financial position::

    >>> position = amounts('position')
    >>> show(position, 'CASH', 'CUST', 'INV', 'TREC', 'PPE', 'A')
    [114500, 18000, 10000, 4800, 23000, 170300]
    >>> show(position, 'SUPP', 'TPAY', 'L', 'CAP', 'NET', 'E', 'LE')
    [24800, 14750, 54550, 100000, 15750, 115750, 170300]
    >>> position['CHECK']
    Decimal('0.00')

The statement of cash flows::

    >>> cash = amounts('cash_flow')
    >>> show(cash, 'PBT', 'DEPR', 'DCUST', 'DINV', 'DSUPP', 'OPE')
    [22500, 1000, -18000, -10000, 24800, 23500]
    >>> show(cash, 'INVT', 'FINT', 'INC', 'OPEN', 'CLOSE', 'UNC')
    [-24000, 115000, 114500, 0, 114500, 0]
    >>> show(amounts('cash_flow', 4, 5), 'OPEN', 'INC', 'CLOSE', 'UNC')
    [76000, 24000, 100000, 0]

The statement of changes in equity::

    >>> equity = amounts('equity')
    >>> show(equity, 'OPEN', 'CONT', 'NP', 'OTH', 'CLOSE')
    [0, 100000, 15750, 0, 115750]

Close the result of the year, the statements of the year do not change::

    >>> situation = Journal(name='Closing', code='CLO', type='situation')
    >>> situation.save()
    >>> post(dt.date(year, 12, 31),
    ...     ('401.01.000', 50000), ('501.01.000', -20000),
    ...     ('603.01.000', -6000),
    ...     ('613.02.000', -1000), ('701.04.000', -500), ('611.01.000', -6750),
    ...     ('305.01.000', -15750), journal=situation)
    >>> show(amounts('income'), 'NREV', 'NP', 'UNC')
    [50000, 15750, 0]
    >>> show(amounts('position'), 'NET', 'E', 'CHECK')
    [15750, 115750, 0]
    >>> show(amounts('equity'), 'NP', 'OTH', 'CLOSE')
    [15750, 0, 115750]
    >>> show(amounts('cash_flow'), 'PBT', 'INC', 'UNC')
    [22500, 114500, 0]

The trial balance::

    >>> context = statement_context('position', 3, 3)
    >>> with config.set_context(accounts='sub', **context):
    ...     rows = {r.code: (r.opening, r.debit, r.credit, r.closing)
    ...         for r in TrialBalance.find([])}
    >>> [int(x) for x in rows['105.01.000']], [int(x) for x in rows['201.01.000']]
    ([0, 58000, 0, 58000], [34800, 0, 0, 34800])
    >>> [int(x) for x in rows['105.00.000']]
    [0, 58000, 0, 58000]
    >>> with config.set_context(accounts='major', **context):
    ...     {r.code[3:] for r in TrialBalance.find([])}
    {'.00.000'}

Print the statements and the trial balance::

    >>> for kind in ['position', 'income', 'cash_flow', 'equity']:
    ...     context = statement_context(
    ...         kind, 1, 12, detail=True, comparison=True,
    ...         from_date_comparison=dt.date(year - 1, 1, 1),
    ...         to_date_comparison=dt.date(year - 1, 12, 31))
    ...     with config.set_context(**context):
    ...         lines = Line.find([('statement', '=', context['statement'])])
    ...         for name in ['account.mx.statement',
    ...                 'account.mx.statement.xlsx']:
    ...             extension, content, _, title = Report(name).execute(lines)
    ...             assert title.startswith('Statement of ')
    ...             print(kind, extension, content[:4] in {b'%PDF', b'PK\x03\x04'})
    position pdf True
    position xlsx True
    income pdf True
    income xlsx True
    cash_flow pdf True
    cash_flow xlsx True
    equity pdf True
    equity xlsx True
    >>> workbook = load_workbook(io.BytesIO(content))
    >>> cells = [r for r in workbook.active.iter_rows(values_only=True)]
    >>> [r for r in cells if r[0] == 'Closing balances'][0][1:]
    (100000, 0, 0, 15750, 0, 115750)
    >>> with config.set_context(accounts='all', **context):
    ...     rows = TrialBalance.find([])
    ...     extension, content, _, _ = Report(
    ...         'account.mx.trial_balance.xlsx').execute(rows)
    ...     Report('account.mx.trial_balance').execute(rows)[0]
    'pdf'
    >>> cells = [r for r in load_workbook(
    ...     io.BytesIO(content)).active.iter_rows(values_only=True)]
    >>> cells[-1][1:]
    ('Total of the Period', None, 316050, 316050, None)

Open the moves of a line::

    >>> context = statement_context('income', 1, 12)
    >>> with config.set_context(**context):
    ...     line, = Line.find([
    ...         ('statement', '=', context['statement']), ('code', '=', 'REV')])
    ...     open_lines = Wizard('account.mx.statement.line.open', [line])
    ...     len(open_lines.actions[0])
    1

Customize a copy::

    >>> statement, = Statement.find([('kind', '=', 'income')])
    >>> copy = Statement(statement.duplicate()[0].id)
    >>> copy.name = 'My statement'
    >>> copy.company = company
    >>> line = [l for l in copy.lines if l.code == 'REV'][0]
    >>> line.codes = '401-xx'
    >>> copy.save()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    StatementCodesError: ...
    >>> line.codes = '401, !401.01'
    >>> line = [l for l in copy.lines if l.code == 'OINC'][0]
    >>> line.accounts.append(account('401.01.000'))
    >>> copy.save()
    >>> with config.set_context(**dict(context, statement=copy.id)):
    ...     values = {l.code: int(l.amount) for l in Line.find([
    ...         ('statement', '=', copy.id),
    ...         ('code', 'in', ['REV', 'OINC', 'NP'])])}
    >>> values == {'REV': 0, 'OINC': 50000, 'NP': 15750}
    True
