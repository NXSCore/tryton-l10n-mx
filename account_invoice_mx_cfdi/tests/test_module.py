# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import base64
import datetime as dt
import unittest
from decimal import Decimal
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from trytond.modules.account_invoice_mx_cfdi import cfdi, pac
from trytond.modules.account_invoice_mx_cfdi.globales import (
    get_period, informacion_global)
from trytond.modules.account_invoice_mx_cfdi.pac import get_pac
from trytond.modules.account_invoice_mx_cfdi.report import importe_en_letra
from trytond.modules.account_invoice_mx_cfdi.sat_catalog import (
    name_date, read_snapshot)
from trytond.modules.company.tests import CompanyTestMixin
from trytond.tests.test_tryton import ModuleTestCase

from .tools import NO_CERTIFICADO, create_test_csd


def sample_comprobante():
    iva = cfdi.Tax('002', 'Tasa', Decimal('0.16'), Decimal('1000'),
        Decimal('160'))
    ret_isr = cfdi.Tax('001', 'Tasa', Decimal('0.10'), Decimal('1000'),
        Decimal('100'), retencion=True)
    return cfdi.Comprobante(
        emisor_rfc='EKU9003173C9', emisor_nombre='ESCUELA KEMPER URGATE',
        emisor_regimen='601', receptor_rfc='URE180429TM6',
        receptor_nombre='UNIVERSIDAD ROBOTICA ESPAÑOLA',
        receptor_domicilio_fiscal='86991', receptor_regimen='601',
        uso_cfdi='G03', lugar_expedicion='42501',
        fecha='2026-11-30T10:00:00', forma_pago='03', metodo_pago='PUE',
        folio='INV-1',
        conceptos=[
            cfdi.Concepto('80101507', Decimal(2), 'E48', 'Consultoría  |  TI',
                Decimal('500'), impuestos=[iva, ret_isr]),
            cfdi.Concepto('01010101', Decimal(1), 'H87', 'Sin impuestos',
                Decimal('50'), objeto_imp='01'),
            ])


class CFDITestCase(unittest.TestCase):
    "Test the CFDI generator (without database)"

    def setUp(self):
        self.csd = cfdi.CSD(*create_test_csd())

    def test_csd(self):
        self.assertEqual(self.csd.no_certificado, NO_CERTIFICADO)
        self.assertEqual(self.csd.rfc, 'EKU9003173C9')

    def test_totals(self):
        t = cfdi.totals(sample_comprobante())
        self.assertEqual(t['subtotal'], Decimal('1050.00'))
        self.assertEqual(t['total_trasladados'], Decimal('160.00'))
        self.assertEqual(t['total_retenidos'], Decimal('100.00'))
        self.assertEqual(t['total'], Decimal('1110.00'))

    def test_cadena_original(self):
        root = cfdi.build(sample_comprobante(), self.csd)
        cadena = cfdi.cadena_original(root)
        self.assertEqual(cadena,
            '||4.0|INV-1|2026-11-30T10:00:00|03|30001000000500003416|'
            '1050.00|MXN|1110.00|I|01|PUE|42501|'
            'EKU9003173C9|ESCUELA KEMPER URGATE|601|'
            'URE180429TM6|UNIVERSIDAD ROBOTICA ESPAÑOLA|86991|601|G03|'
            '80101507|2.000000|E48|Consultoría / TI|500.000000|1000.00|02|'
            '1000.00|002|Tasa|0.160000|160.00|'
            '1000.00|001|Tasa|0.100000|100.00|'
            '01010101|1.000000|H87|Sin impuestos|50.000000|50.00|01|'
            '001|100.00|100.00|'
            '1000.00|002|Tasa|0.160000|160.00|160.00||')

    def test_discount(self):
        comprobante = sample_comprobante()
        concepto = comprobante.conceptos[0]
        concepto.valor_unitario = Decimal('600')
        concepto.descuento = Decimal('200')
        root = cfdi.build(comprobante, self.csd)
        self.assertEqual(root.get('SubTotal'), '1250.00')
        self.assertEqual(root.get('Descuento'), '200.00')
        self.assertEqual(root.get('Total'), '1110.00')
        cadena = cfdi.cadena_original(root)
        self.assertIn('|1250.00|200.00|MXN|1110.00|', cadena)
        self.assertIn('|600.000000|1200.00|200.00|02|', cadena)
        self.assertIn('|50.000000|50.00|01|', cadena)

    def concepto(self, amount, rate='0.16', name='x', **values):
        amount = Decimal(amount)
        base = amount - values.get('descuento', 0)
        return cfdi.Concepto('01010101', Decimal(1), 'H87', name, amount,
            impuestos=[cfdi.Tax('002', 'Tasa', Decimal(rate), base,
                    cfdi.money(base * Decimal(rate)))], **values)

    def test_distribute_discounts(self):
        lines = ['33.33', '33.33', '33.34', '0.07', '19.99']
        for discount in ['0.01', '10', '77.77', '119']:
            with self.subTest(discount=discount):
                conceptos = [self.concepto(x) for x in lines]
                conceptos.append(self.concepto('50', rate='0'))
                conceptos.append(self.concepto('-' + discount))
                comprobante = sample_comprobante()
                comprobante.conceptos = conceptos
                total = cfdi.totals(comprobante)['total']
                comprobante.conceptos = cfdi.distribute_discounts(conceptos)
                totals = cfdi.totals(comprobante)
                self.assertEqual(totals['total'], total)
                self.assertEqual(totals['descuento'], Decimal(discount))
                for concepto in comprobante.conceptos:
                    self.assertGreaterEqual(concepto.neto, 0)
                    for x in concepto.impuestos:
                        self.assertEqual(x.base, concepto.neto)
                        self.assertGreater(x.base, 0)
                        lower, upper = cfdi._limits(x.base, x.tasa)
                        self.assertLessEqual(lower, x.importe)
                        self.assertLessEqual(x.importe, upper)
                self.assertEqual(comprobante.conceptos[-1].descuento, 0)

    def test_distribute_discounts_error(self):
        for conceptos in [
                [self.concepto('10'), self.concepto('-11')],
                [self.concepto('10', rate='0'), self.concepto('-1')],
                ]:
            with self.assertRaises(cfdi.NegativeError):
                cfdi.distribute_discounts(conceptos)

    def test_ticket(self):
        sale = [
            [self.concepto('100', descuento=Decimal('10'))],
            [self.concepto('50'), self.concepto('-20')],
            [self.concepto('30', rate='0')]]
        concepto, = cfdi.ticket('T1', sale)
        self.assertEqual(concepto.no_identificacion, 'T1')
        self.assertEqual(concepto.importe, Decimal('160.00'))
        self.assertEqual(concepto.descuento, Decimal('10.00'))
        self.assertEqual(
            [(x.tasa, x.base, x.importe) for x in concepto.impuestos], [
                (Decimal('0.16'), Decimal('120.00'), Decimal('19.20')),
                (Decimal('0'), Decimal('30.00'), Decimal('0.00'))])

    def test_ticket_returned(self):
        self.assertEqual(cfdi.ticket('T1', [
                    [self.concepto('50'), self.concepto('-50')]]), [])
        with self.assertRaises(cfdi.NegativeError):
            cfdi.ticket('T1', [[self.concepto('50'), self.concepto('-51')]])

    def test_ticket_rounding(self):
        # 10 lines of 0.03 have a tax of 0.00 but their total one of 0.05
        conceptos = cfdi.ticket(
            'T1', [[self.concepto('0.03')] for _ in range(10)])
        self.assertEqual(len(conceptos), 10)
        self.assertEqual(
            sum(c.impuestos[0].importe for c in conceptos), 0)

    def test_get_period(self):
        date = dt.date
        for code, day, start, end in [
                ('01', date(2026, 2, 3), date(2026, 2, 3), date(2026, 2, 3)),
                ('02', date(2026, 2, 11), date(2026, 2, 9),
                    date(2026, 2, 15)),
                # The week does not mix two months
                ('02', date(2026, 4, 1), date(2026, 4, 1), date(2026, 4, 5)),
                ('02', date(2026, 3, 31), date(2026, 3, 30),
                    date(2026, 3, 31)),
                ('03', date(2026, 2, 15), date(2026, 2, 1),
                    date(2026, 2, 15)),
                ('03', date(2026, 2, 16), date(2026, 2, 16),
                    date(2026, 2, 28)),
                ('04', date(2026, 2, 16), date(2026, 2, 1),
                    date(2026, 2, 28)),
                ('05', date(2026, 11, 30), date(2026, 11, 1),
                    date(2026, 12, 31)),
                ('05', date(2028, 2, 29), date(2028, 1, 1),
                    date(2028, 2, 29)),
                ]:
            with self.subTest(code=code, day=day):
                self.assertEqual(get_period(code, day), (start, end))

    def test_informacion_global(self):
        self.assertEqual(
            informacion_global('05', dt.date(2026, 12, 31))['global_meses'],
            '18')
        self.assertEqual(
            informacion_global('04', dt.date(2026, 1, 31)), {
                'global_periodicidad': '04',
                'global_meses': '01',
                'global_anio': 2026,
                })

    def test_locales(self):
        comprobante = sample_comprobante()
        local = cfdi.ImpuestoLocal
        comprobante.locales = [
            local('ISH', Decimal('3.5'), Decimal('30.00')),
            local('ISH', Decimal('3.5'), Decimal('5.00')),
            local('5 al millar', Decimal('0.5'), Decimal('5.00'), True),
            local('Cedular', Decimal('2.5'), Decimal('25.00'), True)]
        t = cfdi.totals(comprobante)
        self.assertEqual(t['total'], Decimal('1115.00'))
        root = cfdi.build(comprobante, self.csd)
        self.assertEqual(root.get('Total'), '1115.00')
        self.assertTrue(cfdi.cadena_original(root).endswith(
                '|160.00|160.00|1.0|30.00|35.00|'
                '5 al millar|0.50|5.00|Cedular|2.50|25.00|ISH|3.50|35.00||'))

    def test_pago(self):
        iva = cfdi.Tax('002', 'Tasa', Decimal('0.16'), Decimal('1000'),
            Decimal('160'))
        isr = cfdi.Tax('001', 'Tasa', Decimal('0.10'), Decimal('1000'),
            Decimal('100'), retencion=True)
        invoice = sample_comprobante()
        invoice.conceptos = [cfdi.Concepto(
                '80101507', Decimal(1), 'E48', 'Consultoría',
                Decimal('1000'), impuestos=[iva, isr])]
        invoice_xml = cfdi.to_bytes(cfdi.build(invoice))  # Total 1060.00
        uuid = '5803EB8D-81CD-4557-8719-26632D2FA434'
        comprobante = sample_comprobante()
        comprobante.tipo_comprobante = 'P'
        comprobante.moneda = 'XXX'
        comprobante.forma_pago = comprobante.metodo_pago = None
        comprobante.uso_cfdi = 'CP01'
        comprobante.conceptos = [cfdi.concepto_pago()]
        comprobante.pagos = [cfdi.Pago(
                '2026-11-30T09:00:00', '03', 'USD', Decimal('18.5'),
                documentos=[cfdi.PagoDocumento(
                        uuid, 'USD', 2, Decimal('1060'), Decimal('530'),
                        impuestos=cfdi.prorate_taxes(
                            invoice_xml, Decimal('530')))])]
        root = cfdi.build(comprobante, self.csd)
        self.assertEqual(root.get('Total'), '0')
        self.assertEqual(root.get('SubTotal'), '0')
        self.assertEqual(cfdi.cadena_original(root),
            '||4.0|INV-1|2026-11-30T10:00:00|30001000000500003416|'
            '0|XXX|0|P|01|42501|'
            'EKU9003173C9|ESCUELA KEMPER URGATE|601|'
            'URE180429TM6|UNIVERSIDAD ROBOTICA ESPAÑOLA|86991|601|CP01|'
            '84111506|1|ACT|Pago|0|0|01|'
            '2.0|925.00|9250.00|1480.00|9805.00|'
            '2026-11-30T09:00:00|03|USD|18.500000|530.00|'
            + uuid + '|USD|1|2|1060.00|530.00|530.00|02|'
            '500.000000|001|Tasa|0.100000|50.000000|'
            '500.000000|002|Tasa|0.160000|80.000000|'
            '001|50.000000|500.000000|002|Tasa|0.160000|80.000000||')

    def test_pago_currency(self):
        "Test a payment in pesos of invoices in dollars and in pesos"
        iva = cfdi.Tax('002', 'Tasa', Decimal('0.16'), Decimal('100'),
            Decimal('16'))
        invoice = sample_comprobante()
        invoice.conceptos = [cfdi.Concepto(
                '80101507', Decimal(1), 'E48', 'Consultoría',
                Decimal('100'), impuestos=[iva])]
        taxes = cfdi.prorate_taxes(
            cfdi.to_bytes(cfdi.build(invoice)), Decimal('116'))
        uuid = '5803EB8D-81CD-4557-8719-26632D2FA434'
        dollars = cfdi.PagoDocumento(
            uuid, 'USD', 1, Decimal('116'), Decimal('116'),
            monto=Decimal('2115.20'), impuestos=taxes)
        comprobante = sample_comprobante()
        comprobante.tipo_comprobante = 'P'
        comprobante.pagos = [cfdi.Pago(
                '2026-11-30T09:00:00', '03', documentos=[dollars])]

        def nodes(name):
            root = cfdi.build(comprobante, self.csd)
            return root.findall('.//{*}' + name)

        pago, = nodes('Pago')
        self.assertEqual(pago.get('MonedaP'), 'MXN')
        self.assertEqual(pago.get('TipoCambioP'), '1')
        self.assertEqual(pago.get('Monto'), '2115.20')
        document, = nodes('DoctoRelacionado')
        self.assertEqual(document.get('MonedaDR'), 'USD')
        self.assertEqual(document.get('ImpPagado'), '116.00')
        rate = Decimal(document.get('EquivalenciaDR'))
        self.assertEqual(str(rate), '0.0548411498')
        # The limits of the SAT for the amount
        half = Decimal('0.005')
        half_rate = Decimal('0.00000000005')
        self.assertGreaterEqual(
            Decimal('2115.20'), (116 - half) / (rate + half_rate) - half)
        self.assertLessEqual(
            Decimal('2115.20'), (116 + half) / (rate - half_rate) + half)
        tax, = nodes('TrasladoP')
        self.assertEqual(
            Decimal(tax.get('BaseP')),
            cfdi.money(100 / rate, cfdi.SIX))
        totals, = nodes('Totales')
        self.assertEqual(totals.get('TotalTrasladosBaseIVA16'), '1823.45')
        self.assertEqual(totals.get('TotalTrasladosImpuestoIVA16'), '291.75')
        self.assertEqual(totals.get('MontoTotalPagos'), '2115.20')

        comprobante.pagos[0].documentos.append(cfdi.PagoDocumento(
                uuid, 'MXN', 1, Decimal('116'), Decimal('116'),
                impuestos=taxes))
        self.assertEqual(
            [d.get('EquivalenciaDR') for d in nodes('DoctoRelacionado')],
            ['0.0548411498', '1.0000000000'])
        totals, = nodes('Totales')
        self.assertEqual(totals.get('MontoTotalPagos'), '2231.20')
        self.assertEqual(totals.get('TotalTrasladosBaseIVA16'), '1923.45')

    def test_sign_and_verify(self):
        root = cfdi.build(sample_comprobante(), self.csd)
        cadena = cfdi.sign(root, self.csd)
        signature = base64.b64decode(root.get('Sello'))
        # Raises InvalidSignature if the seal does not match
        self.csd.certificate.public_key().verify(
            signature, cadena.encode('utf-8'), padding.PKCS1v15(),
            hashes.SHA256())

    def test_demo_pac(self):
        root = cfdi.build(sample_comprobante(), self.csd)
        cfdi.sign(root, self.csd)
        stamped = get_pac('demo').stamp(cfdi.to_bytes(root))
        tfd = cfdi.read_tfd(stamped)
        self.assertEqual(len(tfd['UUID']), 36)
        self.assertEqual(tfd['SelloCFD'], root.get('Sello'))
        # The stamp does not change the original string of the voucher
        self.assertEqual(
            cfdi.cadena_original(etree.fromstring(stamped)),
            cfdi.cadena_original(root))

    def test_demo_pac_idempotent(self):
        root = cfdi.build(sample_comprobante(), self.csd)
        cfdi.sign(root, self.csd)
        xml = cfdi.to_bytes(root)
        first, second = [
            cfdi.read_tfd(get_pac('demo').stamp(xml))['UUID']
            for _ in range(2)]
        self.assertEqual(first, second)

    def test_csd_check(self):
        self.csd.check('EKU9003173C9')
        with self.assertRaises(cfdi.CSDError):
            self.csd.check('URE180429TM6')
        with self.assertRaises(cfdi.CSDError):
            self.csd.check('EKU9003173C9', now=dt.datetime(
                    2100, 1, 1, tzinfo=dt.timezone.utc))
        self.csd.private_key = cfdi.CSD(*create_test_csd()).private_key
        with self.assertRaises(cfdi.CSDError):
            self.csd.check('EKU9003173C9')

    def test_clean(self):
        self.assertEqual(cfdi.clean('a|b  c\n d', 100), 'a/b c d')
        self.assertEqual(cfdi.clean('x' * 30, 20), 'x' * 20)
        self.assertIsNone(cfdi.clean(None, 20))

    def test_importe_en_letra(self):
        for total, expected in [
                ('0.50', "CERO PESOS 50/100 M.N."),
                ('1.00', "UN PESO 00/100 M.N."),
                ('21.00', "VEINTIÚN PESOS 00/100 M.N."),
                ('100.00', "CIEN PESOS 00/100 M.N."),
                ('1590.05',
                    "MIL QUINIENTOS NOVENTA PESOS 05/100 M.N."),
                ('31101.00',
                    "TREINTA Y UN MIL CIENTO UN PESOS 00/100 M.N."),
                ('1000000.00', "UN MILLÓN DE PESOS 00/100 M.N."),
                ('2000001.00', "DOS MILLONES UN PESOS 00/100 M.N."),
                ]:
            with self.subTest(total=total):
                self.assertEqual(importe_en_letra(total, 'MXN'), expected)
        self.assertEqual(
            importe_en_letra('5.10', 'USD'), "CINCO 10/100 USD")

    def test_name_date(self):
        self.assertEqual(name_date('20261120'), dt.date(2026, 11, 20))
        self.assertEqual(name_date('30112026'), dt.date(2026, 11, 30))
        self.assertIsNone(name_date('99999999'))


class FinkokTestCase(unittest.TestCase):
    "Test reading the responses of Finkok (without network)"

    def result(self, xml):
        finkok = get_pac('finkok', username='u', password='p')
        node = etree.fromstring('<r xmlns="t">%s</r>' % xml)
        return finkok, patch.object(finkok, '_call', return_value=node)

    def test_stamp(self):
        finkok, call = self.result(
            '<xml>&lt;a/&gt;</xml><UUID>U</UUID>')
        with call:
            self.assertEqual(finkok.stamp(b'<x/>'), b'<a/>')

    def test_stamp_rejected(self):
        finkok, call = self.result(
            '<Incidencias><Incidencia><CodigoError>CFDI40147</CodigoError>'
            '<MensajeIncidencia>CP</MensajeIncidencia></Incidencia>'
            '</Incidencias>')
        with call, self.assertRaisesRegex(pac.PACRejected, 'CFDI40147 CP'):
            finkok.stamp(b'<x/>')

    def test_cancel(self):
        csd = cfdi.CSD(*create_test_csd())
        for code, detail, expected in [
                ('201', 'Cancelado sin aceptación', 'cancelled'),
                ('201', 'En proceso', 'pending'),
                ('202', '', 'pending'),
                ]:
            finkok, call = self.result(
                '<Folios><Folio><EstatusUUID>%s</EstatusUUID>'
                '<EstatusCancelacion>%s</EstatusCancelacion></Folio>'
                '</Folios>' % (code, detail))
            with self.subTest(code=code, detail=detail), call:
                self.assertEqual(
                    finkok.cancel(csd, 'U', 'R', '02'), expected)
        finkok, call = self.result(
            '<Folios><Folio><EstatusUUID>205</EstatusUUID></Folio></Folios>')
        with call, self.assertRaises(pac.PACError) as error:
            finkok.cancel(csd, 'U', 'R', '02')
        self.assertNotIsInstance(error.exception, pac.PACRejected)

    def test_status(self):
        for state, detail, expected in [
                ('Vigente', '', 'stamped'),
                ('Vigente', 'En proceso', 'pending'),
                ('Vigente', 'Solicitud rechazada', 'rejected'),
                ('Cancelado', 'Plazo vencido', 'cancelled'),
                ('No Encontrado', '', 'unknown'),
                ]:
            finkok, call = self.result(
                '<sat><Estado>%s</Estado><EstatusCancelacion>%s'
                '</EstatusCancelacion></sat>' % (state, detail))
            with self.subTest(state=state, detail=detail), call:
                self.assertEqual(
                    finkok.status('U', 'E', 'R', '1.00'), expected)
        finkok, call = self.result(
            '<sat><Estado>Vigente</Estado>'
            '<EsCancelable>No Cancelable</EsCancelable></sat>')
        with call:
            self.assertEqual(
                finkok.status('U', 'E', 'R', '1.00'), 'not_cancelable')


class SATSnapshotTestCase(unittest.TestCase):
    "Test the copy of the SAT catalog included in the module"

    @classmethod
    def setUpClass(cls):
        cls.data = read_snapshot()

    def test_counts(self):
        self.assertGreater(len(self.data['prodserv']), 50000)
        self.assertGreater(len(self.data['codigo_postal']), 90000)
        self.assertGreater(len(self.data['unidad']), 2000)

    def test_codes(self):
        codes = {(c['catalog'], c['code']): c for c in self.data['codes']}
        self.assertIn(('c_RegimenFiscal', '601'), codes)
        self.assertIn(('c_FormaPago', '03'), codes)
        self.assertIn(('c_Impuesto', '002'), codes)
        self.assertIn(('c_Moneda', 'MXN'), codes)
        g03 = codes[('c_UsoCFDI', 'G03')]
        self.assertIn('601', g03['regimenes'].split(','))
        self.assertNotIn('605', g03['regimenes'].split(','))
        self.assertFalse(codes[('c_RegimenFiscal', '601')]['fisica'])

    def test_zero_padding(self):
        self.assertTrue(all(
                len(p['code']) == 8 for p in self.data['prodserv']))
        self.assertTrue(all(
                len(c['code']) == 5 for c in self.data['codigo_postal']))
        units = {u['code'] for u in self.data['unidad']}
        self.assertTrue({'H87', 'E48', 'KGM', 'HUR'} <= units)


class AccountInvoiceMxCfdiTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account Invoice MX CFDI module"
    module = 'account_invoice_mx_cfdi'
    extras = ['sale_discount']


del ModuleTestCase
