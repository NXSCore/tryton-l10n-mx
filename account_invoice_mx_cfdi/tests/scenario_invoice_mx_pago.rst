================================
Complemento de pago 2.0 Scenario
================================

Imports::

    >>> from decimal import Decimal
    >>> from unittest.mock import patch

    >>> from cryptography.fernet import Fernet
    >>> from lxml import etree

    >>> from proteus import Model, Report, Wizard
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
    >>> from trytond.tests.tools import activate_modules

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

Pay an invoice in installments, each payment prepares its complement::

    >>> PaymentMethod = Model.get('account.invoice.payment.method')
    >>> Journal = Model.get('account.journal')
    >>> cash_journal, = Journal.find([('type', '=', 'cash')])
    >>> transfer = PaymentMethod(name='Transferencia', journal=cash_journal)
    >>> transfer.credit_account = accounts['cash']
    >>> transfer.debit_account = accounts['cash']
    >>> transfer.mx_forma_pago = sat('c_FormaPago', '03')
    >>> transfer.save()
    >>> Pago = Model.get('mx.cfdi.pago')

    >>> def pay(invoice, amount, method=transfer):
    ...     wizard = Wizard('account.invoice.pay', [invoice])
    ...     wizard.form.amount = Decimal(amount)
    ...     wizard.form.payment_method = method
    ...     wizard.execute('choice')
    ...     if wizard.form_state == 'ask':
    ...         wizard.form.type = 'partial'
    ...         wizard.execute('pay')
    ...     invoice.reload()

    >>> pue = new_invoice(customer)
    >>> pue.click('post')
    >>> pay(pue, '106.00')
    >>> Pago.find([])
    []

    >>> ppd = new_invoice(
    ...     customer, mx_metodo_pago=sat('c_MetodoPago', 'PPD'))
    >>> ppd.click('post')
    >>> ppd.reload()
    >>> ppd.total_amount
    Decimal('106.00')
    >>> pay(ppd, '40.00')
    >>> pago, = Pago.find([])
    >>> pago.amount, pago.forma_pago.code, pago.mx_cfdi_state
    (Decimal('40.00'), '03', None)
    >>> pago.num_operacion = 'SPEI|1'
    >>> pago.click('mx_stamp')
    >>> pago.mx_cfdi_state, pago.mx_cfdi_error
    ('stamped', None)
    >>> root = etree.fromstring(pago.mx_cfdi_xml)
    >>> root.get('TipoDeComprobante'), root.get('Total'), root.get('Moneda')
    ('P', '0', 'XXX')
    >>> root.find('{*}Receptor').get('UsoCFDI')
    'CP01'
    >>> root.find('.//{*}Pago').get('NumOperacion')
    'SPEI/1'
    >>> def document(pago):
    ...     node = etree.fromstring(
    ...         pago.mx_cfdi_xml).find('.//{*}DoctoRelacionado')
    ...     return [node.get(name) for name in [
    ...             'NumParcialidad', 'ImpSaldoAnt', 'ImpPagado',
    ...             'ImpSaldoInsoluto']]
    >>> document(pago)
    ['1', '106.00', '40.00', '66.00']
    >>> root.find('.//{*}DoctoRelacionado').get('IdDocumento') == (
    ...     ppd.mx_cfdi_uuid)
    True
    >>> ext, content, _, name = Report('mx.cfdi.pago').execute([pago])
    >>> ext, bytes(content[:5])
    ('pdf', b'%PDF-')
    >>> pago.delete()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...

A payment method without SAT code leaves it to the user::

    >>> cash = PaymentMethod(name='Caja', journal=cash_journal)
    >>> cash.credit_account = accounts['cash']
    >>> cash.debit_account = accounts['cash']
    >>> cash.save()
    >>> pay(ppd, '66.00', cash)
    >>> ppd.state
    'paid'
    >>> last, = Pago.find([('mx_cfdi_state', '=', None)])
    >>> last.click('mx_stamp')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    CFDIError: ...
    >>> last.forma_pago = sat('c_FormaPago', '01')
    >>> with patch.object(
    ...         pac.DemoPAC, 'stamp', side_effect=pac.PACError("sin red")):
    ...     last.click('mx_stamp')
    >>> last.mx_cfdi_state, last.mx_cfdi_error
    ('to_stamp', 'sin red')
    >>> last.click('mx_stamp')
    >>> last.mx_cfdi_state
    'stamped'
    >>> document(last)
    ['2', '66.00', '66.00', '0.00']

A cancelled complement is replaced with the same installment::

    >>> pago.click('mx_cancel')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> pago.mx_cancel_motivo = '02'
    >>> pago.click('mx_cancel')
    >>> pago.mx_cfdi_state
    'cancelled'
    >>> ppd.click('mx_create_pagos')
    >>> ppd.click('mx_create_pagos')
    >>> new, = Pago.find([('mx_cfdi_state', '=', None)])
    >>> new.forma_pago = sat('c_FormaPago', '03')
    >>> new.click('mx_stamp')
    >>> document(new)
    ['1', '106.00', '40.00', '66.00']
    >>> ppd.reload()
    >>> sorted((d.parcialidad, d.estado) for d in ppd.mx_pagos)
    [(1, 'cancelled'), (1, 'stamped'), (2, 'stamped')]

A credit note lowers the declared balance::

    >>> credited = new_invoice(
    ...     customer, mx_metodo_pago=sat('c_MetodoPago', 'PPD'))
    >>> credited.lines[0].quantity = 2
    >>> credited.click('post')
    >>> credited.reload()
    >>> credit = Wizard('account.invoice.credit', [credited])
    >>> credit.form.with_refund = False
    >>> credit.execute('credit')
    >>> credit_note, = Invoice.find([
    ...         ('total_amount', '<', 0), ('state', '=', 'draft')])
    >>> credit_note.lines[0].quantity = -1
    >>> credit_note.click('post')
    >>> pay(credited, '50.00')
    >>> draft, = Pago.find([('mx_cfdi_state', '=', None)])
    >>> draft.click('mx_stamp')
    >>> document(draft)
    ['1', '106.00', '50.00', '56.00']

Removing a payment removes its draft, but not a stamped one::

    >>> MoveLine = Model.get('account.move.line')
    >>> pay(credited, '10.00')
    >>> draft, = Pago.find([('mx_cfdi_state', '=', None)])
    >>> line = MoveLine(draft.documentos[0].payment_line.id)
    >>> line.invoice_payment = None
    >>> line.save()
    >>> Pago.find([('mx_cfdi_state', '=', None)])
    []
    >>> stamped_pago, = Pago.find([
    ...         ('documentos.invoice', '=', credited.id)])
    >>> line = MoveLine(stamped_pago.documentos[0].payment_line.id)
    >>> line.invoice_payment = None
    >>> line.save()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
