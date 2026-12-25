===================
Account MX Scenario
===================

Imports::

    >>> import datetime as dt
    >>> import io
    >>> import zipfile
    >>> from decimal import Decimal

    >>> from lxml import etree

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import create_fiscalyear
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

Fees invoice gets the VAT and withholding taxes from its account::

    >>> Invoice = Model.get('account.invoice')
    >>> supplier = Party(name='Contadora')
    >>> supplier.save()
    >>> invoice = Invoice(type='in', party=supplier)
    >>> invoice.invoice_date = dt.date(year, 1, 15)
    >>> line = invoice.lines.new()
    >>> line.account = account('603.34.000')
    >>> line.description = 'Honorarios'
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('1000')
    >>> invoice.click('post')
    >>> invoice.total_amount
    Decimal('953.33')
    >>> invoice.account.code
    '201.01.000'
    >>> sorted((l.account.code, l.debit, l.credit)
    ...     for l in invoice.move.lines) == [
    ...     ('119.01.000', Decimal('160.00'), Decimal(0)),
    ...     ('201.01.000', Decimal(0), Decimal('953.33')),
    ...     ('216.04.000', Decimal(0), Decimal('100.00')),
    ...     ('216.10.002', Decimal(0), Decimal('106.67')),
    ...     ('603.34.000', Decimal('1000.00'), Decimal(0))]
    True

The tax codes show the amounts of the period::

    >>> TaxCode = Model.get('account.tax.code')
    >>> with config.set_context(periods=[p.id for p in fiscalyear.periods]):
    ...     amounts = {c.name: c.amount for c in TaxCode.find([])}
    >>> amounts['Base IVA 16% compras']
    Decimal('1000.00')
    >>> amounts['Importe IVA 16% compras']
    Decimal('160.00')
    >>> amounts['Importe Retención ISR 10% honorarios']
    Decimal('100.00')

The border rule replaces the VAT rate::

    >>> TaxRule = Model.get('account.tax.rule')
    >>> supplier.supplier_tax_rule, = TaxRule.find([
    ...         ('name', 'like', 'Compras en región fronteriza%')])
    >>> supplier.save()
    >>> invoice = Invoice(type='in', party=supplier)
    >>> line = invoice.lines.new()
    >>> line.account = account('603.55.000')
    >>> [t.name for t in line.taxes]
    ['IVA 8% compras (región fronteriza)']

Export the chart and the trial balance to the SAT::

    >>> def export(tipo):
    ...     wizard = Wizard('account.mx.electronic')
    ...     wizard.form.tipo = tipo
    ...     wizard.form.anio = year
    ...     wizard.form.mes = '1'
    ...     wizard.execute('generate')
    ...     with zipfile.ZipFile(io.BytesIO(wizard.form.archivo)) as archive:
    ...         name, = archive.namelist()
    ...         return etree.fromstring(archive.read(name))
    >>> root = export('catalogo')
    >>> len(root)
    1076
    >>> levels = {n.get('NumCta'): (
    ...         n.get('Nivel'), n.get('SubCtaDe'), n.get('Natur'))
    ...     for n in root}
    >>> levels['102.00.000'], levels['102.01.000'], levels['171.01.000']
    (('1', None, 'D'), ('2', '102.00.000', 'D'), ('2', '171.00.000', 'A'))
    >>> balance = {n.get('NumCta'): n.get('SaldoFin')
    ...     for n in export('balanza')}
    >>> balance['201.00.000'], balance['216.00.000'], balance['603.34.000']
    ('953.33', '206.67', '1000.00')

Add an account of the company below a subaccount::

    >>> bank = account('102.01.000')
    >>> own = Account(name='BBVA', code='102.01.001', parent=bank)
    >>> own.type = bank.type
    >>> own.mx_codigo_agrupador = bank.mx_codigo_agrupador
    >>> own.save()
    >>> Move = Model.get('account.move')
    >>> Journal = Model.get('account.journal')
    >>> move = Move(date=dt.date(year, 1, 20))
    >>> move.journal, = Journal.find([('code', '=', 'MISC')])
    >>> for code, field in [
    ...         ('102.01.001', 'debit'), ('301.01.000', 'credit')]:
    ...     line = move.lines.new()
    ...     line.account = account(code)
    ...     setattr(line, field, Decimal('500'))
    >>> move.click('post')
    >>> [(n.get('Nivel'), n.get('SubCtaDe'), n.get('CodAgrup'))
    ...     for n in export('catalogo') if n.get('NumCta') == '102.01.001']
    [('3', '102.01.000', '102.01')]
    >>> balance = {n.get('NumCta'): n.get('SaldoFin')
    ...     for n in export('balanza')}
    >>> {balance[c] for c in ['102.00.000', '102.01.000', '102.01.001']}
    {'500.00'}
