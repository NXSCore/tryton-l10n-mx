=========================
Invoice CFDI 4.0 Scenario
=========================

Imports::

    >>> import datetime as dt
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
    >>> from trytond.modules.account_invoice_mx_cfdi import cfdi, pac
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
    >>> print(update.form.summary)  # doctest: +ELLIPSIS
    Catalog: catCFDI_V_4_...xls
    <BLANKLINE>
    SAT Catalog Code: ... new, 0 updated, 0 deactivated
    SAT Product or Service Code: ... new, 0 updated, 0 deactivated
    SAT Unit Code: ... new, 0 updated, 0 deactivated
    SAT Postal Code: ... new, 0 updated, 0 deactivated
    >>> ProdServ = Model.get('mx.sat.prodserv')
    >>> ProdServ.find([('rec_name', 'ilike', '%consultor%')]) != []
    True
    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')
    >>> print(update.form.summary)  # doctest: +ELLIPSIS
    Catalog: ...
    <BLANKLINE>
    SAT Catalog Code: 0 new, 0 updated, 0 deactivated
    SAT Product or Service Code: 0 new, 0 updated, 0 deactivated
    SAT Unit Code: 0 new, 0 updated, 0 deactivated
    SAT Postal Code: 0 new, 0 updated, 0 deactivated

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
    >>> company.mx_csd_no_certificado
    '30001000000500003416'

The secrets are write only::

    >>> company.reload()
    >>> company.mx_csd_key, company.mx_csd_password
    (None, None)
    >>> company.mx_csd_key_saved
    True
    >>> password.encode() in bytes(company.mx_csd_password_encrypted)
    False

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

Create and post the invoice, it is stamped automatically::

    >>> Invoice = Model.get('account.invoice')
    >>> invoice = Invoice(type='out', party=customer)
    >>> invoice.mx_uso_cfdi.code
    'G03'
    >>> line = invoice.lines.new()
    >>> line.product = product
    >>> line.quantity = 3
    >>> line.unit_price = Decimal('500')
    >>> invoice.total_amount
    Decimal('1590.00')
    >>> invoice.mx_uso_cfdi = sat('c_UsoCFDI', 'CN01')
    >>> invoice.click('post')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    CFDIError: ...
    >>> invoice.mx_uso_cfdi = sat('c_UsoCFDI', 'G03')
    >>> invoice.click('post')
    >>> invoice.reload()
    >>> invoice.state
    'posted'
    >>> invoice.mx_cfdi_state
    'stamped'
    >>> len(invoice.mx_cfdi_uuid)
    36

Check the generated XML::

    >>> root = etree.fromstring(invoice.mx_cfdi_xml)
    >>> root.get('Total'), root.get('SubTotal'), root.get('TipoDeComprobante')
    ('1590.00', '1500.00', 'I')
    >>> receptor = root.find('{http://www.sat.gob.mx/cfd/4}Receptor')
    >>> receptor.get('Rfc'), receptor.get('DomicilioFiscalReceptor')
    ('URE180429TM6', '86991')
    >>> cfdi.read_tfd(invoice.mx_cfdi_xml)['UUID'] == invoice.mx_cfdi_uuid
    True

Credit note references the original CFDI::

    >>> credit = Wizard('account.invoice.credit', [invoice])
    >>> credit.form.with_refund = False
    >>> credit.execute('credit')
    >>> credit_note, = Invoice.find([('total_amount', '<', 0)])
    >>> credit_note.click('post')
    >>> credit_note.reload()
    >>> root = etree.fromstring(credit_note.mx_cfdi_xml)
    >>> root.get('TipoDeComprobante')
    'E'
    >>> rel = root.find('.//{http://www.sat.gob.mx/cfd/4}CfdiRelacionado')
    >>> rel.get('UUID') == invoice.mx_cfdi_uuid
    True

Print the CFDI::

    >>> report = Report('account.invoice.mx_cfdi')
    >>> ext, content, _, name = report.execute([invoice])
    >>> ext, bytes(content[:5])
    ('pdf', b'%PDF-')

The stamp survives a lost answer from the PAC::

    >>> def new_invoice(party, **values):
    ...     invoice = Invoice(type='out', party=party, **values)
    ...     line = invoice.lines.new()
    ...     line.product = product
    ...     line.quantity = 1
    ...     line.unit_price = Decimal('100')
    ...     invoice.save()
    ...     return invoice
    >>> lost = new_invoice(customer)
    >>> lost.lines[0].description = 'Con | barra'
    >>> with patch.object(
    ...         pac.DemoPAC, 'stamp', side_effect=pac.PACError("sin red")):
    ...     lost.click('post')
    >>> lost.reload()
    >>> lost.state, lost.mx_cfdi_state, lost.mx_cfdi_error
    ('posted', 'to_stamp', 'sin red')
    >>> signed = bytes(lost.mx_cfdi_signed)
    >>> lost.mx_cancel_motivo = '02'
    >>> lost.click('cancel')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> lost.reload()
    >>> lost.click('mx_stamp')
    >>> lost.reload()
    >>> lost.mx_cfdi_state, lost.mx_cfdi_error
    ('stamped', None)
    >>> stamped = bytes(lost.mx_cfdi_xml)
    >>> cfdi.read_sello(stamped) == cfdi.read_sello(signed)
    True
    >>> '|' in etree.fromstring(stamped).find(
    ...     './/{*}Concepto').get('Descripcion')
    False

A rejected CFDI is sealed again::

    >>> rejected = new_invoice(customer)
    >>> with patch.object(
    ...         pac.DemoPAC, 'stamp', side_effect=pac.PACRejected("malo")):
    ...     rejected.click('post')
    >>> rejected.reload()
    >>> rejected.mx_cfdi_state, rejected.mx_cfdi_error
    ('error', 'malo')
    >>> bool(rejected.mx_cfdi_signed)
    False
    >>> rejected.click('mx_stamp')
    >>> rejected.reload()
    >>> rejected.mx_cfdi_state
    'stamped'

A cancellation may wait for the receiver::

    >>> rejected.mx_cancel_motivo = '02'
    >>> with patch.object(pac.DemoPAC, 'cancel', return_value='pending'):
    ...     rejected.click('cancel')
    >>> rejected.reload()
    >>> rejected.state, rejected.mx_cfdi_state
    ('posted', 'cancel_pending')
    >>> with patch.object(pac.DemoPAC, 'status', return_value='rejected'):
    ...     rejected.click('mx_check_cancel')
    >>> rejected.reload()
    >>> rejected.state, rejected.mx_cfdi_state
    ('posted', 'stamped')
    >>> with patch.object(pac.DemoPAC, 'cancel', return_value='pending'), \
    ...         patch.object(
    ...             pac.DemoPAC, 'status', return_value='not_cancelable'):
    ...     rejected.click('cancel')
    >>> rejected.reload()
    >>> rejected.state, rejected.mx_cfdi_state, bool(rejected.mx_cfdi_error)
    ('posted', 'stamped', True)
    >>> with patch.object(pac.DemoPAC, 'cancel', return_value='pending'):
    ...     rejected.click('cancel')
    >>> with patch.object(pac.DemoPAC, 'status', return_value='cancelled'):
    ...     rejected.click('mx_check_cancel')
    >>> rejected.reload()
    >>> rejected.state, rejected.mx_cfdi_state
    ('cancelled', 'cancelled')

A customer without RFC must be declared as such::

    >>> walk_in = Party(name='Mostrador')
    >>> walk_in.save()
    >>> sale = new_invoice(walk_in)
    >>> sale.click('post')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    CFDIError: ...
    >>> walk_in.mx_tipo_receptor = 'publico'
    >>> walk_in.save()
    >>> _ = category.customer_taxes.pop()
    >>> category.save()
    >>> sale = new_invoice(walk_in)
    >>> [t.name for t in sale.lines[0].taxes]
    ['IVA 16%']
    >>> sale.click('post')
    >>> sale.reload()
    >>> root = etree.fromstring(sale.mx_cfdi_xml)
    >>> node = root.find('{*}InformacionGlobal')
    >>> today = dt.date.today()
    >>> node.get('Periodicidad'), int(node.get('Meses')) == today.month
    ('01', True)
    >>> root.find('{*}Receptor').get('Rfc')
    'XAXX010101000'
    >>> root.find('.//{*}Concepto').get('ClaveProdServ')
    '01010101'

    >>> foreigner = Party(name='Acme Inc', mx_tipo_receptor='extranjero')
    >>> foreigner.save()
    >>> export = new_invoice(foreigner)
    >>> export.click('post')
    >>> export.reload()
    >>> root = etree.fromstring(export.mx_cfdi_xml)
    >>> root.find('{*}Receptor').get('Rfc')
    'XEXX010101000'
    >>> root.find('{*}InformacionGlobal') is None
    True

Cancel the invoice in SAT (motivo 02)::

    >>> invoice.click('cancel')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> invoice.mx_cancel_motivo = '02'
    >>> invoice.save()
    >>> invoice.allow_cancel
    True
    >>> invoice.click('cancel')
    >>> invoice.reload()
    >>> invoice.state, invoice.mx_cfdi_state
    ('cancelled', 'cancelled')
