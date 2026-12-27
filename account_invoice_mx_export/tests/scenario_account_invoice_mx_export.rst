================================
Mexican Export Invoice Scenario
================================

Imports::

    >>> import datetime as dt
    >>> from decimal import Decimal

    >>> from cryptography.fernet import Fernet
    >>> from lxml import etree

    >>> from proteus import Model, Report, Wizard
    >>> from trytond import config as trytond_config
    >>> from trytond.modules.account.tests.tools import (
    ...     create_chart, create_fiscalyear, create_tax, get_accounts)
    >>> from trytond.modules.account_invoice.tests.tools import (
    ...     set_fiscalyear_invoice_sequences)
    >>> from trytond.modules.account_invoice_mx_cfdi.tests.tools import (
    ...     create_test_csd, sat)
    >>> from trytond.modules.company.tests.tools import (
    ...     create_company, get_company)
    >>> from trytond.modules.currency.tests.tools import get_currency
    >>> from trytond.tests.tools import activate_modules

Set the key that encrypts the secrets::

    >>> section = 'account_invoice_mx_cfdi'
    >>> if not trytond_config.has_section(section):
    ...     trytond_config.add_section(section)
    >>> trytond_config.set(
    ...     section, 'fernet_key', Fernet.generate_key().decode())

Activate modules::

    >>> config = activate_modules('account_invoice_mx_export')

Load the SAT catalogs shipped with the module::

    >>> update = Wizard('mx.sat.catalog.update')
    >>> update.form.source = 'snapshot'
    >>> update.execute('update')

Create the countries::

    >>> Country = Model.get('country.country')
    >>> mexico = Country(name='México', code='MX', code3='MEX')
    >>> mexico.save()
    >>> usa = Country(name='United States', code='US', code3='USA')
    >>> usa.save()
    >>> germany = Country(name='Germany', code='DE', code3='DEU')
    >>> germany.save()
    >>> Subdivision = Model.get('country.subdivision')
    >>> texas = Subdivision(
    ...     country=usa, name='Texas', code='US-TX', type='state')
    >>> texas.save()

Create Mexican company::

    >>> Party = Model.get('party.party')
    >>> company_party = Party(name='Escuela Kemper Urgate')
    >>> company_party.mx_regimen_fiscal = sat('c_RegimenFiscal', '601')
    >>> rfc = company_party.identifiers.new(type='mx_vat', code='EKU9003173C9')
    >>> address, = company_party.addresses
    >>> address.street_name = 'Av. Juárez'
    >>> address.building_number = '10'
    >>> address.postal_code = '42501'
    >>> address.country = mexico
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

Create the VAT of 0% and the exchange rates::

    >>> iva = create_tax(Decimal('0'))
    >>> iva.name = iva.description = 'IVA 0%'
    >>> iva.mx_impuesto = sat('c_Impuesto', '002')
    >>> iva.save()
    >>> Rate = Model.get('currency.currency.rate')
    >>> usd, eur = get_currency('USD'), get_currency('EUR')
    >>> for currency, value in [
    ...         (company.currency, '20'), (usd, '1'), (eur, '0.8')]:
    ...     rates = Rate.find([('currency', '=', currency.id)])
    ...     rate, = rates or [Rate(currency=currency, date=dt.date.min)]
    ...     rate.rate = Decimal(value)
    ...     rate.save()

Create the customer::

    >>> customer = Party(name='Acme Inc', mx_tipo_receptor='extranjero')
    >>> address, = customer.addresses
    >>> address.street = '1 Main Street'
    >>> address.city = 'Austin'
    >>> address.postal_code = '78701'
    >>> address.country = usa
    >>> customer.save()

Create the products::

    >>> Fraccion = Model.get('mx.sat.fraccion')
    >>> def fraccion(code):
    ...     record, = Fraccion.find([('code', '=', code)])
    ...     return record
    >>> fraccion('6104510100').unidad, fraccion('0709300100').unidad
    ('06', '01')
    >>> ProductCategory = Model.get('product.category')
    >>> category = ProductCategory(name='Export', accounting=True)
    >>> category.account_revenue = accounts['revenue']
    >>> category.customer_taxes.append(iva)
    >>> category.save()
    >>> ProductUom = Model.get('product.uom')
    >>> def uom(name, code):
    ...     unit, = ProductUom.find([('name', '=', name)])
    ...     unit.mx_clave_unidad = sat('c_ClaveUnidad', code)
    ...     unit.save()
    ...     return unit
    >>> unit = uom('Unit', 'H87')
    >>> kilogram, gram = uom('Kilogram', 'KGM'), uom('Gram', 'GRM')
    >>> ProductTemplate = Model.get('product.template')
    >>> def create_product(name, unit, prodserv, code=None, type='goods'):
    ...     template = ProductTemplate(name=name, type=type)
    ...     template.default_uom = unit
    ...     template.list_price = Decimal('10')
    ...     template.account_category = category
    ...     template.mx_clave_prod_serv = sat('c_ClaveProdServ', prodserv)
    ...     if code:
    ...         template.mx_fraccion = fraccion(code)
    ...     template.save()
    ...     product, = template.products
    ...     return product
    >>> skirt = create_product('Falda', unit, '01010101')
    >>> eggplant = create_product(
    ...     'Berenjena', gram, '01010101', '0709300100')
    >>> eggplant.suffix_code = 'BER'
    >>> eggplant.save()

Helpers::

    >>> Invoice = Model.get('account.invoice')
    >>> def new_invoice(currency, *lines, party=customer):
    ...     invoice = Invoice(type='out', party=party, currency=currency)
    ...     invoice.mx_uso_cfdi = sat('c_UsoCFDI', 'S01')
    ...     for product, quantity, price in lines:
    ...         line = invoice.lines.new()
    ...         line.product = product
    ...         line.quantity = quantity
    ...         line.unit_price = Decimal(price)
    ...     invoice.save()
    ...     return invoice
    >>> def error(invoice):
    ...     try:
    ...         invoice.click('post')
    ...     except Exception as e:
    ...         return str(e).split(' - ')[0]
    >>> def cce(invoice):
    ...     invoice.click('post')
    ...     invoice.reload()
    ...     assert invoice.mx_cfdi_state == 'stamped'
    ...     root = etree.fromstring(invoice.mx_cfdi_xml)
    ...     return root, root.find('.//{*}ComercioExterior')

An invoice is not an export by default::

    >>> invoice = new_invoice(usd, (skirt, 1, '10'))
    >>> invoice.mx_exportacion.code, invoice.mx_comercio_exterior
    ('01', False)
    >>> root, node = cce(invoice)
    >>> root.get('Exportacion'), node
    ('01', None)

The missing data of an export are asked::

    >>> invoice = new_invoice(usd, (skirt, 2, '100'), (eggplant, 5000, '0.01'))
    >>> invoice.mx_exportacion = sat('c_Exportacion', '02')
    >>> invoice.mx_comercio_exterior
    True
    >>> invoice.save()
    >>> def show_error():
    ...     message = error(invoice)
    ...     invoice.reload()
    ...     return message
    >>> show_error()  # doctest: +ELLIPSIS
    'A value is required for field "Incoterm" in record...'
    >>> invoice.mx_incoterm = 'FCA'
    >>> invoice.save()
    >>> show_error()  # doctest: +ELLIPSIS
    'Set the state...'
    >>> address = customer.addresses[0]
    >>> address.subdivision = texas
    >>> address.save()
    >>> show_error()  # doctest: +ELLIPSIS
    'To export with the invoice...'
    >>> identifier = customer.identifiers.new(type='us_ein')
    >>> identifier.code = '91-1144442'
    >>> customer.save()
    >>> invoice.party_tax_identifier = customer.identifiers[0]
    >>> invoice.save()
    >>> show_error()  # doctest: +ELLIPSIS
    'The product of line ... needs a code.'
    >>> skirt.suffix_code = 'FAL'
    >>> skirt.save()
    >>> show_error()  # doctest: +ELLIPSIS
    'Set the tariff code...'
    >>> skirt.template.mx_fraccion = fraccion('6104510100')
    >>> skirt.template.save()

The complement::

    >>> root, node = cce(invoice)
    >>> root.get('Exportacion'), root.get('Total')
    ('02', '250.00')
    >>> receptor = root.find('{*}Receptor')
    >>> receptor.get('NumRegIdTrib'), receptor.get('ResidenciaFiscal')
    ('911144442', 'USA')
    >>> sorted(node.attrib.items())
    [('CertificadoOrigen', '0'), ('ClaveDePedimento', 'A1'), ('Incoterm', 'FCA'), ('TipoCambioUSD', '20.000000'), ('TotalUSD', '250.00'), ('Version', '2.0')]
    >>> dict(node.find('{*}Emisor/{*}Domicilio').attrib)['Estado']
    'HID'
    >>> receptor = node.find('{*}Receptor')
    >>> receptor.get('NumRegIdTrib')
    '911144442'
    >>> sorted(receptor[0].attrib.items())
    [('Calle', '1 Main Street'), ('CodigoPostal', '78701'), ('Estado', 'TX'), ('Municipio', 'Austin'), ('Pais', 'USA')]
    >>> def goods(node):
    ...     return [tuple(m.attrib.values())
    ...         for m in node.iterfind('{*}Mercancias/{*}Mercancia')]
    >>> for values in goods(node):
    ...     print(values)
    ('FAL', '6104510100', '2.000', '06', '100.000000', '200.00')
    ('BER', '0709300100', '5.000', '01', '10.000000', '50.00')

Print it::

    >>> extension, content, _, _ = Report(
    ...     'account.invoice.mx_cfdi').execute([invoice])
    >>> extension, bytes(content[:4])
    ('pdf', b'%PDF')

The credit note is also an export::

    >>> credit = Wizard('account.invoice.credit', [invoice])
    >>> credit.form.with_refund = False
    >>> credit.execute('credit')
    >>> credit_note, = Invoice.find([('total_amount', '<', 0)])
    >>> root, node = cce(credit_note)
    >>> root.get('TipoDeComprobante'), node.get('TotalUSD')
    ('E', '250.00')

An invoice in euros to Germany, with a consignee, a discount and a service::

    >>> german = Party(name='Muster GmbH', mx_tipo_receptor='extranjero')
    >>> address, = german.addresses
    >>> address.street_name = 'Hauptstraße'
    >>> address.building_number = '5'
    >>> address.city = 'Berlin'
    >>> address.postal_code = '10115'
    >>> address.country = germany
    >>> _ = german.identifiers.new(type='eu_vat', code='DE136695976')
    >>> german.save()
    >>> hour = uom('Hour', 'E48')
    >>> freight = create_product('Flete', hour, '78101800', type='service')
    >>> freight.suffix_code = 'FLE'
    >>> freight.save()
    >>> skirt.template.mx_fraccion = fraccion('0709300100')
    >>> skirt.template.save()
    >>> invoice = new_invoice(
    ...     eur, (skirt, 4, '10'), (skirt, 1, '10'), (freight, 1, '8'),
    ...     (skirt, -1, '4'), party=german)
    >>> invoice.mx_exportacion = sat('c_Exportacion', '02')
    >>> invoice.mx_incoterm = 'DAP'
    >>> invoice.mx_destinatario = customer.addresses[0]
    >>> invoice.mx_certificado_origen = 'CERT-001'
    >>> invoice.mx_exportador_confiable = 'MX/123'
    >>> invoice.save()
    >>> show_error()  # doctest: +ELLIPSIS
    'Set the customs quantity on line "..." of ... The unit of the tariff code is: Kilogram.'
    >>> skirt.template.mx_factor_aduana = Decimal('0.25')
    >>> skirt.template.save()
    >>> invoice.lines[1].mx_cantidad_aduana = Decimal('0.3')
    >>> invoice.save()
    >>> root, node = cce(invoice)
    >>> root.get('TipoCambio'), node.get('TipoCambioUSD')
    ('25.000000', '20.000000')
    >>> node.get('CertificadoOrigen'), node.get('NumCertificadoOrigen')
    ('1', 'CERT-001')
    >>> for values in goods(node):
    ...     print(values)
    ('FAL', '0709300100', '1.300', '01', '48.076923', '62.50')
    ('FLE', '1.000', '99', '10.000000', '10.00')
    >>> node.get('TotalUSD')
    '72.50'
    >>> consignee = node.find('{*}Destinatario')
    >>> consignee.get('Nombre'), consignee.get('NumRegIdTrib')
    ('Acme Inc', '911144442')
    >>> node.find('{*}Receptor/{*}Domicilio').get('Estado')
    'Berlin'

The trusted exporter is only for the European Union::

    >>> invoice = new_invoice(usd, (skirt, 1, '10'))
    >>> invoice.mx_exportacion = sat('c_Exportacion', '02')
    >>> invoice.mx_incoterm = 'FCA'
    >>> invoice.mx_exportador_confiable = 'MX/123'
    >>> invoice.save()
    >>> show_error()  # doctest: +ELLIPSIS
    'The trusted exporter number of the invoice "..." is only for the European Union.'
