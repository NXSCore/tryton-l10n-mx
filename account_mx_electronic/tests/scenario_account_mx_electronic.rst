=================================
Contabilidad electrónica Scenario
=================================

Imports::

    >>> import datetime as dt
    >>> import io
    >>> import zipfile
    >>> from decimal import Decimal

    >>> from lxml import etree

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import (
    ...     create_chart, create_fiscalyear, get_accounts)
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.tests.tools import activate_modules

    >>> year = dt.date.today().year

Activate modules::

    >>> config = activate_modules('account_mx_electronic')

Create Mexican company, fiscal year and chart::

    >>> Party = Model.get('party.party')
    >>> company_party = Party(name='Escuela Kemper Urgate')
    >>> _ = company_party.identifiers.new(type='mx_vat', code='EKU9003173C9')
    >>> company_party.save()
    >>> _ = create_company(party=company_party, currency='MXN')
    >>> company = get_company()
    >>> fiscalyear = set_fiscalyear_invoice_sequences(create_fiscalyear(
    ...     today=(dt.date(year, 1, 1), dt.date(year, 12, 31))))
    >>> fiscalyear.click('create_period')
    >>> _ = create_chart(company)
    >>> accounts = get_accounts()

Helpers to export and read a file::

    >>> def export(tipo, mes, **values):
    ...     wizard = Wizard('account.mx.electronic')
    ...     wizard.form.tipo = tipo
    ...     wizard.form.anio = year
    ...     wizard.form.mes = str(mes)
    ...     for name, value in values.items():
    ...         setattr(wizard.form, name, value)
    ...     wizard.execute('generate')
    ...     return wizard.form
    >>> def read(result):
    ...     with zipfile.ZipFile(io.BytesIO(result.archivo)) as archive:
    ...         name, = archive.namelist()
    ...         return etree.fromstring(archive.read(name))
    >>> def balances(result):
    ...     return {n.get('NumCta'): [n.get(a) for a in [
    ...                 'SaldoIni', 'Debe', 'Haber', 'SaldoFin']]
    ...         for n in read(result)}

Post moves in January, February and in an adjustment period::

    >>> Move = Model.get('account.move')
    >>> Journal = Model.get('account.journal')
    >>> Period = Model.get('account.period')
    >>> journal, = Journal.find([('type', '=', 'cash')])
    >>> adjustment = Period(name='Ajuste', type='adjustment')
    >>> adjustment.fiscalyear = fiscalyear
    >>> adjustment.start_date = adjustment.end_date = dt.date(year, 12, 31)
    >>> adjustment.save()
    >>> def post(date, debit, credit, amount, period=None, state='posted'):
    ...     move = Move(journal=journal, description='Asiento')
    ...     if not period:
    ...         period, = Period.find([
    ...                 ('type', '=', 'standard'),
    ...                 ('start_date', '<=', date),
    ...                 ('end_date', '>=', date)])
    ...     move.period = period
    ...     move.date = date
    ...     for account, name in [(debit, 'debit'), (credit, 'credit')]:
    ...         line = move.lines.new(account=account)
    ...         setattr(line, name, Decimal(amount))
    ...     move.save()
    ...     if state == 'posted':
    ...         move.click('post')
    >>> cash, revenue = accounts['cash'], accounts['revenue']
    >>> post(dt.date(year, 1, 10), cash, revenue, 100)

An account with moves needs its SAT code::

    >>> export('balanza', 1)  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ExportError: ...

    >>> Code = Model.get('mx.sat.codigo_agrupador')
    >>> def set_code(account, number, code):
    ...     account.code = number
    ...     account.mx_codigo_agrupador, = Code.find([('code', '=', code)])
    ...     account.save()
    >>> set_code(cash, '102-01', '102.01')
    >>> set_code(revenue, '401-01', '401.01')
    >>> set_code(accounts['receivable'], '105-01', '105.01')
    >>> set_code(accounts['payable'], '201-01', '201.01')
    >>> set_code(accounts['expense'], '601-01', '601.84')
    >>> Code.find([('rec_name', 'ilike', '102.01%')])[0].name
    'Bancos nacionales'

    >>> post(dt.date(year, 2, 10), cash, revenue, 50)
    >>> post(dt.date(year, 2, 28), revenue, cash, 20)
    >>> post(dt.date(year, 2, 28), revenue, cash, 5, state='draft')
    >>> post(dt.date(year, 12, 31), cash, revenue, 7, period=adjustment)

    >>> result = export('balanza', 1)
    >>> result.nombre == 'EKU9003173C9%s01BN.zip' % year
    True
    >>> balances(result) == {
    ...     '102-01': ['0.00', '100.00', '0.00', '100.00'],
    ...     '401-01': ['0.00', '0.00', '100.00', '100.00']}
    True
    >>> result = export('balanza', 2)
    >>> balances(result) == {
    ...     '102-01': ['100.00', '50.00', '20.00', '130.00'],
    ...     '401-01': ['100.00', '20.00', '50.00', '130.00']}
    True
    >>> bool(result.avisos)
    True
    >>> balances(export('balanza', 12))['102-01']
    ['130.00', '0.00', '0.00', '130.00']
    >>> balances(export('balanza', 13))['102-01']
    ['130.00', '7.00', '0.00', '137.00']
    >>> result = export('balanza', 2, tipo_envio='C',
    ...     fecha_modificacion=dt.date(year, 3, 1))
    >>> read(result).get('TipoEnvio'), result.nombre[-6:]
    ('C', 'BC.zip')

A parent account adds up its children::

    >>> Account = Model.get('account.account')
    >>> parent = Account(name='Bancos')
    >>> parent.save()
    >>> set_code(parent, '102', '102')
    >>> bank2 = Account(name='Banco 2', type=cash.type, parent=parent)
    >>> bank2.save()
    >>> set_code(bank2, '102-02', '102.01')
    >>> post(dt.date(year, 3, 1), bank2, revenue, 30)
    >>> values = balances(export('balanza', 3))
    >>> values['102'] == values['102-02'] == ['0.00', '30.00', '0.00', '30.00']
    True
    >>> node, = [n for n in read(export('catalogo', 3))
    ...     if n.get('NumCta') == '102-02']
    >>> node.get('SubCtaDe'), node.get('Nivel'), node.get('Natur')
    ('102', '2', 'D')

Post a supplier invoice with its UUID::

    >>> supplier = Party(name='Proveedor')
    >>> _ = supplier.identifiers.new(type='mx_vat', code='URE180429TM6')
    >>> supplier.save()
    >>> Invoice = Model.get('account.invoice')
    >>> def supplier_invoice(day, uuid=None):
    ...     invoice = Invoice(type='in', party=supplier)
    ...     invoice.invoice_date = dt.date(year, 4, day)
    ...     line = invoice.lines.new()
    ...     line.account = accounts['expense']
    ...     line.description = 'Papelería'
    ...     line.quantity = 1
    ...     line.unit_price = Decimal('10')
    ...     invoice.mx_uuid_recibido = uuid
    ...     invoice.click('post')
    ...     return invoice
    >>> uuid = '5803eb8d-81cd-4557-8719-26632d2fa434'
    >>> bill = supplier_invoice(3, uuid)
    >>> bill.mx_uuid_recibido == uuid.upper()
    True
    >>> pending = supplier_invoice(4)
    >>> pending.mx_uuid_recibido = 'malo'
    >>> pending.save()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ValidationError: ...

    >>> result = export('polizas', 4, tipo_solicitud='AF',
    ...     num_orden='ABC1234567/%02d' % (year % 100))
    >>> root = read(result)
    >>> len(root), len(root[0])
    (2, 2)
    >>> 'Proveedor' in root[0].get('Concepto')
    True
    >>> node = root[0][0][0]
    >>> node.get('UUID_CFDI') == uuid.upper(), node.get('RFC')
    (True, 'URE180429TM6')
    >>> node.get('MontoTotal')
    '10.00'
    >>> len(root[1][0]), bool(result.avisos)
    (0, True)
    >>> root = read(export('auxiliar', 4, tipo_solicitud='DE',
    ...     num_tramite='AB123456789012'))
    >>> sorted((n.get('NumCta'), len(n), n.get('SaldoFin')) for n in root)
    [('201-01', 2, '20.00'), ('601-01', 2, '20.00')]

Errors::

    >>> export('polizas', 4, tipo_solicitud='AF',
    ...     num_orden='1')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ExportError: ...
    >>> export('catalogo', 13)  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ExportError: ...
    >>> export('polizas', 5, tipo_solicitud='AF',
    ...     num_orden='ABC1234567/26')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ExportError: ...
