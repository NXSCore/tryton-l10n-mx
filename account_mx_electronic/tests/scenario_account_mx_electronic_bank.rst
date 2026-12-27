===================================
Electronic Accounting Bank Scenario
===================================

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

Load the SAT catalogs::

    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')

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
    >>> def nodes(root):
    ...     return [(line.get('NumCta'), etree.QName(n).localname, n)
    ...         for move in root for line in move for n in line
    ...         if etree.QName(n).localname in {
    ...             'Cheque', 'Transferencia', 'OtrMetodoPago'}]
    >>> order = {
    ...     'tipo_solicitud': 'AF',
    ...     'num_orden': 'ABC1234567/%02d' % (year % 100)}

Set the grouping codes::

    >>> Account = Model.get('account.account')
    >>> Code = Model.get('mx.sat.codigo_agrupador')
    >>> def set_code(account, number, code):
    ...     account.code = number
    ...     account.mx_codigo_agrupador, = Code.find([('code', '=', code)])
    ...     account.save()
    >>> bank2 = Account(name='Banco 2', type=accounts['cash'].type)
    >>> bank2.save()
    >>> set_code(accounts['cash'], '102-01', '102.01')
    >>> set_code(bank2, '102-02', '102.01')
    >>> set_code(accounts['revenue'], '401-01', '401.01')
    >>> set_code(accounts['receivable'], '105-01', '105.01')
    >>> set_code(accounts['payable'], '201-01', '201.01')
    >>> set_code(accounts['expense'], '601-01', '601.84')

Create the bank accounts::

    >>> Bank = Model.get('bank')
    >>> BankAccount = Model.get('bank.account')
    >>> def create_bank(name, code=None):
    ...     party = Party(name=name)
    ...     party.save()
    ...     bank = Bank(party=party, mx_codigo=code)
    ...     bank.save()
    ...     return bank
    >>> def create_account(owner, number, bank=None):
    ...     account = BankAccount(bank=bank)
    ...     account.owners.append(Party(owner.id))
    ...     _ = account.numbers.new(type='other', number=number)
    ...     account.save()
    ...     return account
    >>> create_bank('Malo', '12')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ValidationError: ...
    >>> supplier = Party(name='Proveedor')
    >>> _ = supplier.identifiers.new(type='mx_vat', code='URE180429TM6')
    >>> supplier.save()
    >>> customer = Party(name='Cliente')
    >>> _ = customer.identifiers.new(type='mx_vat', code='CACX7605101P8')
    >>> customer.save()
    >>> own = create_account(company.party, '0020 1007 7777 7777 71')
    >>> own2 = create_account(
    ...     company.party, '12345', create_bank('BBVA', '012'))
    >>> supplier_account = create_account(supplier, '032180000118359719')
    >>> customer_account = create_account(
    ...     customer, '987654', create_bank('Foreign Bank', '999'))

Create the payment methods::

    >>> Journal = Model.get('account.journal')
    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> SATCode = Model.get('mx.sat.code')
    >>> journal, = Journal.find([('type', '=', 'cash')])
    >>> def payment_form(code):
    ...     found, = SATCode.find([
    ...         ('catalog', '=', 'c_FormaPago'), ('code', '=', code)])
    ...     return found
    >>> def create_method(name, code):
    ...     method = PaymentMethod(name=name, journal=journal)
    ...     method.credit_account = method.debit_account = accounts['cash']
    ...     method.mx_forma_pago = payment_form(code)
    ...     method.mx_cuenta_bancaria = own
    ...     method.save()
    ...     return method
    >>> transfer = create_method('Transferencia', '03')
    >>> check = create_method('Cheque', '02')
    >>> debit_card = create_method('Tarjeta', '28')

Helpers to pay an invoice::

    >>> Invoice = Model.get('account.invoice')
    >>> def create_invoice(type, party, month, uuid=None):
    ...     invoice = Invoice(type=type, party=party)
    ...     invoice.invoice_date = dt.date(year, month, 3)
    ...     line = invoice.lines.new()
    ...     line.account = accounts['expense' if type == 'in' else 'revenue']
    ...     line.description = 'Servicio'
    ...     line.quantity = 1
    ...     line.unit_price = Decimal('100')
    ...     if uuid:
    ...         invoice.mx_uuid_recibido = uuid
    ...     invoice.click('post')
    ...     return invoice
    >>> def start(invoice, method, month):
    ...     wizard = Wizard('account.invoice.pay', [invoice])
    ...     wizard.form.payment_method = method
    ...     wizard.form.date = dt.date(year, month, 5)
    ...     return wizard

A transfer to a supplier, whose only account is proposed::

    >>> uuid = '5803EB8D-81CD-4557-8719-26632D2FA434'
    >>> bill = create_invoice('in', supplier, 1, uuid)
    >>> wizard = start(bill, transfer, 1)
    >>> wizard.form.mx_cuenta_tercero == supplier_account
    True
    >>> wizard.execute('choice')
    >>> result = export('polizas', 1, **order)
    >>> result.avisos
    ''
    >>> (account, name, node), = nodes(read(result))
    >>> account, name
    ('102-01', 'Transferencia')
    >>> dict(node.attrib) == {
    ...     'CtaOri': '002010077777777771', 'BancoOriNal': '002',
    ...     'CtaDest': '032180000118359719', 'BancoDestNal': '032',
    ...     'Fecha': '%s-01-05' % year, 'Benef': 'Proveedor',
    ...     'RFC': 'URE180429TM6', 'Monto': '100.00'}
    True

The folio ledger has the voucher of the invoice and that of its payment::

    >>> result = export('folios', 1, **order)
    >>> result.nombre == 'EKU9003173C9%s01XF.zip' % year
    True
    >>> root = read(result)
    >>> [(n[0].get('UUID_CFDI') == uuid, n[0].get('MetPagoAux'))
    ...     for n in sorted(root, key=lambda n: n.get('Fecha'))]
    [(True, None), (True, '03')]

A check from a customer, completed after it is posted::

    >>> invoice = create_invoice('out', customer, 2)
    >>> wizard = start(invoice, check, 2)
    >>> wizard.execute('choice')
    >>> result = export('polizas', 2, **order)
    >>> nodes(read(result))
    []
    >>> bool(result.avisos)
    True
    >>> invoice.reload()
    >>> move = invoice.payment_lines[0].move
    >>> move.state
    'posted'
    >>> move.mx_num_cheque = '123'
    >>> move.save()
    >>> (account, name, node), = nodes(
    ...     read(export('polizas', 2, **order)))
    >>> name
    'Cheque'
    >>> dict(node.attrib) == {
    ...     'Num': '123', 'BanEmisNal': '999', 'BanEmisExt': 'Foreign Bank',
    ...     'CtaOri': '987654', 'Fecha': '%s-02-05' % year,
    ...     'Benef': 'Escuela Kemper Urgate', 'RFC': 'CACX7605101P8',
    ...     'Monto': '100.00'}
    True

The check number is asked by the wizard::

    >>> invoice = create_invoice('out', customer, 3)
    >>> wizard = start(invoice, check, 3)
    >>> wizard.form.mx_num_cheque = '124'
    >>> wizard.execute('choice')
    >>> (_, _, node), = nodes(read(export('polizas', 3, **order)))
    >>> node.get('Num')
    '124'

Other methods do not need bank accounts::

    >>> invoice = create_invoice('out', customer, 4)
    >>> wizard = start(invoice, debit_card, 4)
    >>> wizard.execute('choice')
    >>> result = export('polizas', 4, **order)
    >>> (_, name, node), = nodes(read(result))
    >>> name, node.get('MetPagoPol'), node.get('Benef')
    ('OtrMetodoPago', '99', 'Escuela Kemper Urgate')

A transfer between accounts of the company is reported once::

    >>> Move = Model.get('account.move')
    >>> Period = Model.get('account.period')
    >>> def create_move(month, debit, credit):
    ...     date = dt.date(year, month, 10)
    ...     period, = Period.find([
    ...         ('start_date', '<=', date), ('end_date', '>=', date)])
    ...     move = Move(journal=journal, period=period, date=date)
    ...     move.description = 'Asiento'
    ...     _ = move.lines.new(account=debit, debit=Decimal('50'))
    ...     _ = move.lines.new(account=credit, credit=Decimal('50'))
    ...     return move
    >>> move = create_move(5, bank2, accounts['cash'])
    >>> move.mx_forma_pago = payment_form('03')
    >>> move.mx_cuenta_empresa = own
    >>> move.mx_cuenta_tercero = own2
    >>> move.click('post')
    >>> (account, name, node), = nodes(
    ...     read(export('polizas', 5, **order)))
    >>> account, name, node.get('RFC'), node.get('BancoDestNal')
    ('102-01', 'Transferencia', 'EKU9003173C9', '012')

A move without the data raises a warning, and has no vouchers::

    >>> move = create_move(6, accounts['expense'], accounts['cash'])
    >>> move.click('post')
    >>> bool(export('polizas', 6, **order).avisos)
    True
    >>> bool(export('auxiliar', 6, **order).avisos)
    False
    >>> export('folios', 6, **order)  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    ExportError: ...
