# This file is part of account_mx_electronic.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import datetime as dt
import io
import unittest
import zipfile
from decimal import Decimal
from types import SimpleNamespace

from lxml import etree

from trytond.modules.account_mx_electronic import contabilidad as ce
from trytond.modules.account_mx_electronic.account import naturaleza
from trytond.modules.company.tests import CompanyTestMixin
from trytond.pool import Pool
from trytond.tests.test_tryton import ModuleTestCase, with_transaction

RFC = 'EKU9003173C9'
UUID = '5803EB8D-81CD-4557-8719-26632D2FA434'


def cuentas():
    return [
        ce.Cuenta('102', 'Bancos', 'D', '102', debe_inicial=Decimal(100),
            debe=Decimal('50.5'), haber=Decimal(200)),
        ce.Cuenta('102.01', 'Banco', 'D', '102.01', 2, '102',
            debe_inicial=Decimal(100), debe=Decimal('50.5'),
            haber=Decimal(200)),
        ce.Cuenta('401', 'Ventas', 'A', '401.01', haber=Decimal(80)),
        ]


class ContabilidadTestCase(unittest.TestCase):
    "Test the XML files; each is validated against the SAT schema"

    def polizas(self):
        banco, ventas = cuentas()[1:]
        return [ce.Poliza('ING-1', dt.date(2026, 11, 5), 'Venta | 1', [
                    ce.Transaccion(
                        banco, None, Decimal(80), Decimal(0), [
                            ce.Comprobante(
                                Decimal(10), folio_extranjero='A-1',
                                tax_id='X1', moneda='USD',
                                tipo_cambio=Decimal('18.123456')),
                            ce.Comprobante(
                                Decimal(80), uuid=UUID, rfc=RFC)]),
                    ce.Transaccion(
                        ventas, 'Línea', Decimal(0), Decimal(80)),
                    ])]

    def test_catalogo(self):
        root = etree.fromstring(ce.catalogo(RFC, 2026, 1, cuentas()))
        self.assertEqual(root.get('Mes'), '01')
        self.assertEqual(dict(root[1].attrib), {
                'CodAgrup': '102.01', 'NumCta': '102.01', 'Desc': 'Banco',
                'SubCtaDe': '102', 'Nivel': '2', 'Natur': 'D'})
        self.assertIsNone(root[0].get('SubCtaDe'))

    def test_balanza(self):
        root = etree.fromstring(ce.balanza(RFC, 2026, 13, cuentas()))
        self.assertEqual(
            [[n.get(a) for a in ['SaldoIni', 'Debe', 'Haber', 'SaldoFin']]
                for n in root], [
                ['100.00', '50.50', '200.00', '-49.50'],
                ['100.00', '50.50', '200.00', '-49.50'],
                ['0.00', '0.00', '80.00', '80.00'],
                ])
        self.assertIsNone(root.get('FechaModBal'))
        root = etree.fromstring(ce.balanza(
                RFC, 2026, 1, cuentas(), 'C', '2026-02-03'))
        self.assertEqual(root.get('FechaModBal'), '2026-02-03')

    def test_polizas(self):
        root = etree.fromstring(ce.polizas(
                RFC, 2026, 11, self.polizas(), 'AF',
                num_orden='ABC1234567/26'))
        line = root[0][0]
        self.assertEqual(
            [etree.QName(n).localname for n in line], ['CompNal', 'CompExt'])
        self.assertEqual(line[1].get('TipCamb'), '18.12346')
        self.assertEqual(line.get('Concepto'), 'Venta | 1')

    def test_auxiliar(self):
        root = etree.fromstring(ce.auxiliar(
                RFC, 2026, 11, cuentas(), self.polizas(), 'DE',
                num_tramite='AB123456789012'))
        self.assertEqual(
            [n.get('NumCta') for n in root], ['102.01', '401'])
        self.assertEqual(root[0][0].get('Debe'), '80.00')

    def test_schema_error(self):
        wrong = cuentas()
        wrong[0].codigo_agrupador = '999.99'
        with self.assertRaises(ce.SchemaError):
            ce.catalogo(RFC, 2026, 1, wrong)
        with self.assertRaises(ce.SchemaError):
            ce.polizas(RFC, 2026, 1, self.polizas(), 'AF', num_orden='1')

    def test_archivo(self):
        self.assertEqual(
            ce.nombre('catalogo', RFC, 2026, 1), 'EKU9003173C9202601CT')
        self.assertEqual(
            ce.nombre('balanza', RFC, 2026, 13), 'EKU9003173C9202613BN')
        self.assertEqual(
            ce.nombre('balanza', RFC, 2026, 2, 'C'), 'EKU9003173C9202602BC')
        with zipfile.ZipFile(io.BytesIO(ce.comprimir('A', b'<a/>'))) as z:
            self.assertEqual(z.namelist(), ['A.xml'])

    def test_naturaleza(self):
        for code, expected in [
                ('102.01', 'D'), ('108.01', 'A'), ('171.02', 'A'),
                ('201', 'A'), ('304.01', 'A'), ('305.02', 'D'),
                ('401.01', 'A'), ('402.01', 'D'), ('501.01', 'D'),
                ('503.01', 'A'), ('601.01', 'D'), ('702.04', 'A')]:
            with self.subTest(code=code):
                self.assertEqual(naturaleza(code), expected)


class AccountMxElectronicTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account MX Electronic module"
    module = 'account_mx_electronic'

    @with_transaction()
    def test_comprobante_global(self):
        "The sales on a global invoice use its fiscal folio and total"
        Export = Pool().get('account.mx.electronic', type='wizard')
        party = SimpleNamespace(mx_rfc=None, mx_receptor='publico')
        invoice = SimpleNamespace(
            type='out', party=party, total_amount=Decimal('116'),
            currency=SimpleNamespace(code='MXN'), currency_date=None,
            mx_cfdi_uuid=None, mx_uuid_vigente=UUID.lower(),
            mx_global=SimpleNamespace(amount=Decimal('580')))
        comprobante = Export._comprobante(invoice)
        self.assertEqual(comprobante.uuid, UUID)
        self.assertEqual(comprobante.rfc, 'XAXX010101000')
        self.assertEqual(comprobante.total, Decimal('580'))

        invoice.mx_uuid_vigente = None  # Still not reported
        self.assertIsNone(Export._comprobante(invoice))


del ModuleTestCase
