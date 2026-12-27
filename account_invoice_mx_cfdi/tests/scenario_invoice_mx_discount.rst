============================
Invoice MX Discount Scenario
============================

Imports::

    >>> from decimal import Decimal

    >>> from cryptography.fernet import Fernet
    >>> from lxml import etree

    >>> from proteus import Model, Report, Wizard
    >>> from trytond import config as trytond_config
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

Set the key that encrypts the secrets::

    >>> section = 'account_invoice_mx_cfdi'
    >>> if not trytond_config.has_section(section):
    ...     trytond_config.add_section(section)
    >>> trytond_config.set(
    ...     section, 'fernet_key', Fernet.generate_key().decode())

Activate modules::

    >>> config = activate_modules(
    ...     ['account_invoice_mx_cfdi', 'sale_discount'])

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

Discount on a line::

    >>> Invoice = Model.get('account.invoice')
    >>> invoice = Invoice(type='out', party=customer)
    >>> line = invoice.lines.new()
    >>> line.product = product
    >>> line.quantity = 3
    >>> line.mx_precio_lista = Decimal('500')
    >>> line.mx_descuento = Decimal('.10')
    >>> line.unit_price, line.amount
    (Decimal('450.0000'), Decimal('1350.00'))
    >>> line = invoice.lines.new()
    >>> line.product = goods
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('100')

Discount as a negative line::

    >>> line = invoice.lines.new()
    >>> line.description = 'Promoción'
    >>> line.account = accounts['revenue']
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('-50')
    >>> line.taxes.extend([Tax(iva.id), Tax(isr.id)])
    >>> invoice.click('post')
    >>> invoice.reload()
    >>> invoice.mx_cfdi_state, invoice.untaxed_amount, invoice.total_amount
    ('stamped', Decimal('1400.00'), Decimal('1494.00'))
    >>> root = etree.fromstring(invoice.mx_cfdi_xml)
    >>> root.get('SubTotal'), root.get('Descuento'), root.get('Total')
    ('1600.00', '200.00', '1494.00')
    >>> for concepto in root.findall('.//{*}Concepto'):
    ...     print(concepto.get('ValorUnitario'), concepto.get('Importe'),
    ...         concepto.get('Descuento'), [
    ...             (x.get('Base'), x.get('Importe'))
    ...             for x in concepto.iterfind('{*}Impuestos/*/*')])
    500.000000 1500.00 200.00 [('1300.00', '208.00'), ('1300.00', '130.00')]
    100.000000 100.00 None [('100.00', '16.00')]

    >>> report = Report('account.invoice.mx_cfdi')
    >>> ext, content, _, _ = report.execute([invoice])
    >>> ext, bytes(content[:5])
    ('pdf', b'%PDF-')

The credit note has the same discounts::

    >>> credit = Wizard('account.invoice.credit', [invoice])
    >>> credit.form.with_refund = True
    >>> credit.execute('credit')
    >>> note, = Invoice.find([('total_amount', '<', 0)])
    >>> note.mx_cfdi_state
    'stamped'
    >>> root = etree.fromstring(note.mx_cfdi_xml)
    >>> root.get('SubTotal'), root.get('Descuento'), root.get('Total')
    ('1600.00', '200.00', '1494.00')

A discount needs other lines with the same taxes::

    >>> invoice = Invoice(type='out', party=customer)
    >>> line = invoice.lines.new()
    >>> line.product = goods
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('100')
    >>> line = invoice.lines.new()
    >>> line.description = 'Promoción'
    >>> line.account = accounts['revenue']
    >>> line.quantity = 1
    >>> line.unit_price = Decimal('-50')
    >>> invoice.click('post')  # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
        ...
    CFDIError: ...

The discount of the sales is also on the CFDI::

    >>> template = ProductTemplate(goods.template.id)
    >>> template.salable = True
    >>> template.sale_uom = unit
    >>> template.save()
    >>> Sale = Model.get('sale.sale')
    >>> sale = Sale(party=customer, invoice_method='order')
    >>> line = sale.lines.new()
    >>> line.product = goods
    >>> line.quantity = 2
    >>> line.base_price
    Decimal('100.0000')
    >>> line.discount_rate = Decimal('.25')
    >>> line.unit_price
    Decimal('75.0000')
    >>> sale.click('quote')
    >>> sale.click('confirm')
    >>> invoice, = sale.invoices
    >>> invoice.lines[0].mx_precio_lista, invoice.lines[0].mx_descuento
    (Decimal('100.0000'), Decimal('0.2500'))
    >>> invoice.click('post')
    >>> invoice.reload()
    >>> root = etree.fromstring(invoice.mx_cfdi_xml)
    >>> root.get('SubTotal'), root.get('Descuento'), root.get('Total')
    ('200.00', '50.00', '174.00')
