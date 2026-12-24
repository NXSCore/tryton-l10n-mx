=========================
Factura CFDI 4.0 Scenario
=========================

Imports::

    >>> from decimal import Decimal

    >>> from lxml import etree

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import (
    ...     create_chart, create_fiscalyear, create_tax, get_accounts)
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.account_invoice_mx_cfdi import cfdi
    >>> from trytond.modules.account_invoice_mx_cfdi.tests.tools import (
    ...     create_test_csd, sat)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.tests.tools import activate_modules

Activate modules::

    >>> config = activate_modules('account_invoice_mx_cfdi')

Load the SAT catalogs shipped with the module::

    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')
    >>> print(update.form.summary)  # doctest: +ELLIPSIS
    Catálogo: catCFDI_V_4_...xls
    <BLANKLINE>
    Catálogos generales: ... nuevas, 0 actualizadas, 0 dadas de baja
    c_ClaveProdServ: ... nuevas, 0 actualizadas, 0 dadas de baja
    c_ClaveUnidad: ... nuevas, 0 actualizadas, 0 dadas de baja
    c_CodigoPostal: ... nuevas, 0 actualizadas, 0 dadas de baja
    >>> ProdServ = Model.get('mx.sat.prodserv')
    >>> ProdServ.find([('rec_name', 'ilike', '%consultor%')]) != []
    True
    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')
    >>> print(update.form.summary)  # doctest: +ELLIPSIS
    Catálogo: ...
    <BLANKLINE>
    Catálogos generales: 0 nuevas, 0 actualizadas, 0 dadas de baja
    c_ClaveProdServ: 0 nuevas, 0 actualizadas, 0 dadas de baja
    c_ClaveUnidad: 0 nuevas, 0 actualizadas, 0 dadas de baja
    c_CodigoPostal: 0 nuevas, 0 actualizadas, 0 dadas de baja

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
    >>> root = etree.fromstring(credit_note.mx_cfdi_xml)
    >>> root.get('TipoDeComprobante')
    'E'
    >>> rel = root.find('.//{http://www.sat.gob.mx/cfd/4}CfdiRelacionado')
    >>> rel.get('UUID') == invoice.mx_cfdi_uuid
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
    >>> invoice.state, invoice.mx_cfdi_state
    ('cancelled', 'cancelled')
