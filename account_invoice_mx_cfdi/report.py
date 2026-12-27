# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Printed representation of the CFDI.

The data comes from the stamped XML, not from the invoice, so the print always
matches the fiscal voucher.
"""
from decimal import Decimal
from urllib.parse import urlencode

import segno
from genshi import Markup

from trytond.i18n import gettext
from trytond.pool import Pool
from trytond.report import Report

from . import cfdi
from .catalogs import MOTIVO_CANCELACION
from .exceptions import CFDIError

VERIFICACION_URL = (
    'https://verificacfdi.facturaelectronica.sat.gob.mx/default.aspx?')

UNIDADES = (
    'cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce '
    'trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte '
    'veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis '
    'veintisiete veintiocho veintinueve').split()
DECENAS = (
    '- - - treinta cuarenta cincuenta sesenta setenta ochenta '
    'noventa').split()
CENTENAS = (
    '- ciento doscientos trescientos cuatrocientos quinientos seiscientos '
    'setecientos ochocientos novecientos').split()


def _apocope(words):
    "veintiuno mil -> veintiún mil, treinta y uno mil -> treinta y un mil"
    if words.endswith('veintiuno'):
        return words[:-len('veintiuno')] + 'veintiún'
    if words.endswith('uno'):
        return words[:-1]
    return words


def en_letra(n):
    "Integer in Spanish words, up to 999 999 999 999"
    if n < 30:
        return UNIDADES[n]
    if n < 100:
        tens, rest = divmod(n, 10)
        return DECENAS[tens] + (' y ' + UNIDADES[rest] if rest else '')
    if n == 100:
        return 'cien'
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        return CENTENAS[hundreds] + (' ' + en_letra(rest) if rest else '')
    if n < 10 ** 6:
        thousands, rest = divmod(n, 1000)
        head = 'mil' if thousands == 1 else (
            _apocope(en_letra(thousands)) + ' mil')
    else:
        millions, rest = divmod(n, 10 ** 6)
        head = 'un millón' if millions == 1 else (
            _apocope(en_letra(millions)) + ' millones')
    return head + (' ' + en_letra(rest) if rest else '')


def importe_en_letra(total, moneda):
    total = Decimal(total)
    entero, centavos = divmod(int(total * 100), 100)
    letra = _apocope(en_letra(entero))
    if entero and not entero % 10 ** 6:
        letra += ' de'
    if moneda == 'MXN':
        unidad = 'peso' if entero == 1 else 'pesos'
        return ('%s %s %02d/100 M.N.' % (letra, unidad, centavos)).upper()
    if letra.endswith(' de'):
        letra = letra[:-3]
    return ('%s %02d/100 %s' % (letra, centavos, moneda)).upper()


def url_verificacion(root, uuid):
    "Address of the QR code (Anexo 20, section II)"
    return VERIFICACION_URL + urlencode([
            ('id', uuid),
            ('re', root.find('{*}Emisor').get('Rfc')),
            ('rr', root.find('{*}Receptor').get('Rfc')),
            ('tt', root.get('Total')),
            ('fe', root.get('Sello')[-8:]),
            ])


def numero(value, decimals=2):
    """Amount with thousands separator; without padding zeros after
    `decimals`
    """
    value = Decimal(value or 0)
    exponent = max(decimals, -value.normalize().as_tuple().exponent)
    return '{:,.{}f}'.format(value, exponent)


class CFDIReport(Report):
    "Print of a record with CFDI (ComprobanteMixin)"

    @classmethod
    def get_context(cls, records, header, data):
        pool = Pool()
        SATCode = pool.get('mx.sat.code')
        context = super().get_context(records, header, data)
        record = context['record']
        if not record.mx_cfdi_xml:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_report_not_stamped',
                    invoice=record.rec_name))
        root = cfdi.parse(bytes(record.mx_cfdi_xml))
        tfd = root.find('.//{%s}TimbreFiscalDigital' % cfdi.TFD_NS)

        def sat(catalog, code):
            record = SATCode.search([
                    ('catalog', '=', catalog),
                    ('code', '=', code),
                    ('active', 'in', [True, False]),
                    ], limit=1) if code else None
            return record[0].rec_name if record else (code or '')

        def tax_name(node, suffix=''):
            impuesto = node.get('Impuesto' + suffix)
            factor = node.get('TipoFactor' + suffix)
            name = cfdi.IMPUESTOS.get(impuesto, impuesto)
            if factor == 'Exento':
                return name + ' exento'
            if factor == 'Tasa':
                rate = Decimal(node.get('TasaOCuota' + suffix)) * 100
                return '%s %s %%' % (name, numero(rate, 0))
            return name

        pagos = root.findall('.//{%s}Pago' % cfdi.PAGO_NS)
        if pagos:
            total = pagos[0].get('Monto'), pagos[0].get('MonedaP')
        else:
            total = root.get('Total'), root.get('Moneda')
        address = record.company.party.address_get()
        qr = segno.make(
            url_verificacion(root, tfd.get('UUID')), error='m', micro=False)
        context.update({
                'cfdi': root,
                'tfd': tfd,
                'emisor': root.find('{*}Emisor'),
                'receptor': root.find('{*}Receptor'),
                'informacion_global': root.find('{*}InformacionGlobal'),
                'conceptos': root.findall('{*}Conceptos/{*}Concepto'),
                'traslados': root.findall(
                    '{*}Impuestos/{*}Traslados/{*}Traslado'),
                'retenciones': root.findall(
                    '{*}Impuestos/{*}Retenciones/{*}Retencion'),
                'locales': root.findall(
                    './/{%s}ImpuestosLocales/*' % cfdi.LOCAL_NS),
                'relacionados': root.find('{*}CfdiRelacionados'),
                'domicilio': (
                    ', '.join(address.full_address.splitlines())
                    if address else ''),
                'pagos': pagos,
                # Complements of other modules: (title, [(label, value)],
                # headers, rows)
                'complementos': [],
                'importe_en_letra': importe_en_letra(*total),
                'cadena_tfd': cfdi.tfd_cadena_original(tfd),
                'qr': Markup(qr.svg_inline(omitsize=True, border=0)),
                'numero': numero,
                'redondeo': cfdi.money,
                'sat': sat,
                'tax_name': tax_name,
                'cancelado': record.mx_cfdi_state == 'cancelled',
                'motivo': dict(MOTIVO_CANCELACION).get(
                    record.mx_cancel_motivo) or '',
                # The test certificates of the SAT start with 3000
                'prueba': bool(
                    tfd.get('Leyenda')
                    or tfd.get('NoCertificadoSAT', '').startswith('3000')),
                })
        return context


class InvoiceCFDI(CFDIReport):
    __name__ = 'account.invoice.mx_cfdi'


class PagoCFDI(CFDIReport):
    __name__ = 'mx.cfdi.pago'


class GlobalCFDI(CFDIReport):
    __name__ = 'mx.cfdi.global'
