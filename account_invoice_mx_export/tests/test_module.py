# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import unittest
from decimal import Decimal

from lxml import etree

from trytond.modules.account_invoice_mx_cfdi import cfdi
from trytond.modules.account_invoice_mx_export import cce
from trytond.modules.account_invoice_mx_export.catalogs import (
    CLAVE_UNIDAD, UNIDAD_ADUANA)
from trytond.modules.account_invoice_mx_export.sat_catalog import (
    read_snapshot)
from trytond.modules.company.tests import CompanyTestMixin
from trytond.tests.test_tryton import ModuleTestCase


def sample_comprobante():
    "An export with all the data of the complement"
    comprobante = cfdi.Comprobante(
        emisor_rfc='EKU9003173C9', emisor_nombre='ESCUELA KEMPER URGATE',
        emisor_regimen='601', receptor_rfc='XEXX010101000',
        receptor_nombre='ACME INC', receptor_domicilio_fiscal='42501',
        receptor_regimen='616', uso_cfdi='S01', lugar_expedicion='42501',
        residencia_fiscal='USA', num_reg_id_trib='911144442',
        fecha='2026-12-26T10:00:00', forma_pago='03', metodo_pago='PUE',
        moneda='USD', tipo_cambio=Decimal(20), exportacion='02',
        conceptos=[
            cfdi.Concepto('01010101', Decimal(2), 'H87', 'Falda',
                Decimal('100'), no_identificacion='FAL', objeto_imp='01')])
    address = cce.Domicilio(
        '1 Main | Street', 'TX', 'USA', '78701', municipio='Austin')
    comprobante.complementos.append(cce.ComercioExterior(
            emisor=cce.Domicilio(
                'Av. Juárez', 'HID', 'MEX', '42501', numero_exterior='10',
                numero_interior='A', municipio='003'),
            receptor=address, num_reg_id_trib='911144442',
            destinatario=cce.Destinatario('Store', address, '911144442'),
            tipo_cambio_usd=Decimal(20), incoterm='FCA',
            num_certificado_origen='CERT-001',
            num_exportador_confiable='MX/123', observaciones='Fragile',
            mercancias=[
                cce.Mercancia(
                    'FAL', '01', Decimal('0.3'), Decimal(200),
                    '0709300100')]))
    return comprobante


class ComplementTestCase(unittest.TestCase):
    "Test the foreign trade complement (without database)"

    def test_cadena_original(self):
        cadena = cfdi.cadena_original(cfdi.build(sample_comprobante()))
        address = '1 Main / Street|Austin|TX|USA|78701'
        self.assertTrue(cadena.endswith(
                '|2.0|A1|1|CERT-001|MX/123|FCA|Fragile|20.000000|200.00|'
                'Av. Juárez|10|A|003|HID|MEX|42501|'
                '911144442|' + address + '|'
                '911144442|Store|' + address + '|'
                'FAL|0709300100|0.300|01|666.666667|200.00||'), cadena)

    def test_schema_location(self):
        root = cfdi.build(sample_comprobante())
        self.assertIn(
            'ComercioExterior20.xsd',
            root.get('{%s}schemaLocation' % cfdi.XSI_NS))
        self.assertIn(b'xmlns:cce20=', etree.tostring(root))

    def test_group(self):
        def good(code, fraccion='1', amount=1):
            return cce.Mercancia(
                code, '06', Decimal(amount), Decimal(amount), fraccion)
        result = cce.group([
                good('A'), good('B'), good('A', amount=2), good('A', '2')])
        self.assertEqual(
            [(m.no_identificacion, m.fraccion, m.valor) for m in result],
            [('A', '1', 3), ('B', '1', 1), ('A', '2', 1)])

    def test_snapshot(self):
        fracciones = read_snapshot()['fracciones']
        self.assertGreater(len(fracciones), 10000)
        self.assertEqual({len(f['code']) for f in fracciones}, {10})
        self.assertLessEqual(
            {f['unidad'] for f in fracciones}, {u for u, _ in UNIDAD_ADUANA})
        self.assertLessEqual(
            {f['unidad'] for f in fracciones}, CLAVE_UNIDAD.keys())


class AccountInvoiceMxExportTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account Invoice Mx Export module"
    module = 'account_invoice_mx_export'


del ModuleTestCase
