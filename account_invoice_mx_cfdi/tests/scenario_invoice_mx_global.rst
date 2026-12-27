==================================
Invoice MX Global Invoice Scenario
==================================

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
    >>> company.mx_global_periodicidad = sat('c_Periodicidad', '04')
    >>> company.save()
    >>> company.mx_csd_no_certificado
    '30001000000500003416'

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

Create a product without withholding::

    >>> Tax = Model.get('account.tax')
    >>> category2 = ProductCategory(name='Mercancía', accounting=True)
    >>> category2.account_revenue = accounts['revenue']
    >>> category2.account_expense = accounts['expense']
    >>> category2.customer_taxes.append(Tax(iva.id))
    >>> category2.save()
    >>> template = ProductTemplate(name='Blusa', type='goods')
    >>> template.default_uom = unit
    >>> template.list_price = Decimal('100')
    >>> template.account_category = category2
    >>> template.mx_clave_prod_serv = sat('c_ClaveProdServ', '53101604')
    >>> template.save()
    >>> goods, = template.products

Post sales to the general public, they wait for the global invoice::

    >>> Invoice = Model.get('account.invoice')
    >>> walk_in = Party(name='Mostrador', mx_tipo_receptor='publico')
    >>> walk_in.save()
    >>> def sell(quantities, party=walk_in, forma='01'):
    ...     invoice = Invoice(type='out', party=party)
    ...     invoice.mx_forma_pago = sat('c_FormaPago', forma)
    ...     for quantity in quantities:
    ...         line = invoice.lines.new()
    ...         line.product = goods
    ...         line.quantity = quantity
    ...         line.unit_price = Decimal('100')
    ...     invoice.click('post')
    ...     invoice.reload()
    ...     return invoice
    >>> def credit(invoice, refund=False):
    ...     wizard = Wizard('account.invoice.credit', [invoice])
    ...     wizard.form.with_refund = refund
    ...     wizard.execute('credit')
    ...     note, = Invoice.find([('lines.origin.invoice.id', '=', invoice.id,
    ...                 'account.invoice.line')])
    ...     return note
    >>> sale1 = sell([1])
    >>> bool(sale1.mx_agrupar), sale1.mx_cfdi_state, sale1.mx_cfdi_uuid
    (True, 'to_global', None)
    >>> sale2 = sell([2, 3], forma='04')
    >>> sale3 = sell([4])
    >>> sale4 = sell([1])

Other customers are stamped as always::

    >>> nominative = sell([1], party=customer)
    >>> nominative.mx_cfdi_state
    'stamped'

The withheld taxes are not allowed::

    >>> withheld = Invoice(type='out', party=walk_in)
    >>> line = withheld.lines.new()
    >>> line.product = product
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('100')
    >>> withheld.click('post')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    CFDIError: ...

Return part of a sale before it is reported::

    >>> note = credit(sale2)
    >>> note.lines[0].quantity
    -2.0
    >>> note.lines.remove(note.lines[1])
    >>> note.lines[0].quantity = -1
    >>> note.click('post')
    >>> note.reload()
    >>> note.mx_cfdi_state, note.total_amount
    ('to_global', Decimal('-116.00'))

Refund another one completely, there is nothing to report::

    >>> refund = credit(sale3, refund=True)
    >>> sale3.reload()
    >>> sale3.state, sale3.mx_cfdi_state, refund.mx_cfdi_state
    ('cancelled', None, None)

Create the global invoice::

    >>> Global = Model.get('mx.cfdi.global')
    >>> create = Wizard('mx.cfdi.global.create')
    >>> create.form.periodicidad.code
    '04'
    >>> create.form.date == sale1.invoice_date
    True
    >>> create.form.start_date == sale1.invoice_date.replace(day=1)
    True
    >>> create.execute('create_')
    >>> globale, = Global.find([])
    >>> globale.mx_cfdi_state, globale.amount, len(globale.invoices)
    (None, Decimal('696.00'), 4)
    >>> globale.forma_pago.code
    '04'

A sale can be removed before stamping it::

    >>> _ = globale.invoices.pop(
    ...     [i.id for i in globale.invoices].index(sale4.id))
    >>> globale.save()
    >>> sale4.reload()
    >>> sale4.mx_global, sale4.mx_cfdi_state
    (None, 'to_global')

Stamp it::

    >>> globale.click('mx_stamp')
    >>> globale.reload()
    >>> globale.mx_cfdi_state, globale.amount
    ('stamped', Decimal('580.00'))
    >>> root = etree.fromstring(globale.mx_cfdi_xml)
    >>> node = root.find('{*}InformacionGlobal')
    >>> node.get('Periodicidad'), (
    ...     int(node.get('Meses')) == sale1.invoice_date.month)
    ('04', True)
    >>> root.find('{*}Receptor').get('Nombre')
    'PUBLICO EN GENERAL'
    >>> root.get('Total'), root.get('SubTotal'), root.get('CondicionesDePago')
    ('580.00', '500.00', None)
    >>> conceptos = root.findall('.//{*}Concepto')
    >>> [c.get('Importe') for c in conceptos]
    ['100.00', '400.00']
    >>> [c.get('NoIdentificacion') for c in conceptos] == [
    ...     sale1.number, sale2.number]
    True
    >>> {(c.get('Descripcion'), c.get('ClaveProdServ'), c.get('ClaveUnidad'),
    ...     c.get('Cantidad'), c.get('Unidad')) for c in conceptos}
    {('Venta', '01010101', 'ACT', '1.000000', None)}

    >>> report = Report('mx.cfdi.global')
    >>> ext, content, _, _ = report.execute([globale])
    >>> ext, bytes(content[:5])
    ('pdf', b'%PDF-')

The sales on a stamped global invoice can not be cancelled nor stamped again::

    >>> sale1.reload()
    >>> sale1.mx_global == globale
    True
    >>> sale1.click('mx_stamp')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessButtonError: ...
    >>> sale1.click('cancel')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> _ = globale.invoices.pop()
    >>> globale.save()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> globale.reload()
    >>> sale4.mx_global = globale
    >>> sale4.save()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...
    >>> sale4.reload()
    >>> globale.delete()  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    AccessError: ...

A return is related to the global invoice::

    >>> note1 = credit(sale1, refund=True)
    >>> sale1.reload()
    >>> sale1.state, note1.mx_cfdi_state
    ('cancelled', 'stamped')
    >>> root = etree.fromstring(note1.mx_cfdi_xml)
    >>> root.get('TipoDeComprobante'), root.get('Total')
    ('E', '116.00')
    >>> relation = root.find('.//{*}CfdiRelacionado').get('UUID')
    >>> relation == globale.mx_cfdi_uuid
    True
    >>> concepto = root.find('.//{*}Concepto')
    >>> concepto.get('NoIdentificacion') == sale1.number
    True

Cancel the global invoice and create it again with the pending sales::

    >>> globale.mx_cancel_motivo = '04'
    >>> globale.click('mx_cancel')
    >>> globale.reload()
    >>> globale.mx_cfdi_state, len(globale.invoices), globale.amount
    ('cancelled', 0, Decimal('580.00'))
    >>> create = Wizard('mx.cfdi.global.create')
    >>> create.execute('create_')
    >>> other, = Global.find([('id', '!=', globale.id)])
    >>> other.sustituye == globale
    True
    >>> other.amount, len(other.invoices)
    (Decimal('580.00'), 3)

If the PAC rejects it, it can be fixed and stamped again::

    >>> with patch.object(
    ...         pac.DemoPAC, 'stamp', side_effect=pac.PACRejected("malo")):
    ...     other.click('mx_stamp')
    >>> other.reload()
    >>> other.mx_cfdi_state, other.mx_cfdi_error
    ('error', 'malo')
    >>> other.click('mx_stamp')
    >>> other.reload()
    >>> other.mx_cfdi_state
    'stamped'
    >>> root = etree.fromstring(other.mx_cfdi_xml)
    >>> root.find('{*}CfdiRelacionados').get('TipoRelacion')
    '04'
    >>> relation = root.find('.//{*}CfdiRelacionado').get('UUID')
    >>> relation == globale.mx_cfdi_uuid
    True

There is nothing else to report::

    >>> create = Wizard('mx.cfdi.global.create')
    >>> create.execute('create_')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    CFDIError: ...

A pending sale can still be cancelled or have its own CFDI::

    >>> sale5, sale6 = sell([1]), sell([1])
    >>> sale5.click('cancel')
    >>> sale5.reload()
    >>> sale5.state, sale5.mx_cfdi_state
    ('cancelled', None)
    >>> sale6.click('mx_stamp')
    >>> sale6.reload()
    >>> sale6.mx_cfdi_state
    'stamped'
