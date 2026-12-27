# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Building, original string and sealing of CFDI 4.0.

This file does not use the database: it receives plain data structures and
returns XML bytes, so it can be tested on its own and reused.
"""
import base64
import datetime as dt
from collections import OrderedDict
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from trytond.i18n import gettext

CFDI_NS = 'http://www.sat.gob.mx/cfd/4'
PAGO_NS = 'http://www.sat.gob.mx/Pagos20'
LOCAL_NS = 'http://www.sat.gob.mx/implocal'
XSI_NS = 'http://www.w3.org/2001/XMLSchema-instance'
TFD_NS = 'http://www.sat.gob.mx/TimbreFiscalDigital'
CFDI_SCHEMA_LOCATION = (
    'http://www.sat.gob.mx/cfd/4 '
    'http://www.sat.gob.mx/sitio_internet/cfd/4/cfdv40.xsd')
PAGO_SCHEMA_LOCATION = (
    'http://www.sat.gob.mx/Pagos20 '
    'http://www.sat.gob.mx/sitio_internet/cfd/Pagos/Pagos20.xsd')
LOCAL_SCHEMA_LOCATION = (
    'http://www.sat.gob.mx/implocal '
    'http://www.sat.gob.mx/sitio_internet/cfd/implocal/implocal.xsd')
TFD_SCHEMA_LOCATION = (
    'http://www.sat.gob.mx/TimbreFiscalDigital '
    'http://www.sat.gob.mx/sitio_internet/cfd/TimbreFiscalDigital/'
    'TimbreFiscalDigitalv11.xsd')

IMPUESTOS = {'001': 'ISR', '002': 'IVA', '003': 'IEPS'}

TWO = Decimal('0.01')
SIX = Decimal('0.000001')
TEN = Decimal('0.0000000001')


def money(value, exp=TWO):
    return Decimal(value).quantize(exp, rounding=ROUND_HALF_UP)


def fmt(value, exp=TWO):
    return str(money(value, exp))


def clean(value, size):
    """Free text allowed by the XSD of the SAT.

    The character | separates the fields of the original string and is not
    allowed inside the attributes.
    """
    if value is None:
        return None
    return ' '.join(str(value).replace('|', '/').split())[:size].strip()


# ---------------------------------------------------------------------------
# Input structures
# ---------------------------------------------------------------------------
@dataclass
class Tax:
    impuesto: str            # 001 ISR, 002 IVA, 003 IEPS
    tipo_factor: str         # Tasa, Cuota, Exento
    tasa: Decimal            # always positive, e.g. 0.160000
    base: Decimal
    importe: Decimal         # positive
    retencion: bool = False


@dataclass
class ImpuestoLocal:
    """State or municipal tax or duty.

    It does not go in the lines but in the "Impuestos Locales" 1.0 complement.
    """
    nombre: str
    tasa: Decimal            # as a percentage and positive, e.g. 2.50
    importe: Decimal         # positive
    retencion: bool = False


@dataclass
class Concepto:
    clave_prod_serv: str
    cantidad: Decimal
    clave_unidad: str
    descripcion: str
    valor_unitario: Decimal
    no_identificacion: str = None
    unidad: str = None
    objeto_imp: str = '02'
    descuento: Decimal = Decimal(0)  # before taxes, already out of their bases
    impuestos: list = field(default_factory=list)

    @property
    def importe(self):
        return money(self.cantidad * self.valor_unitario)

    @property
    def neto(self):
        return self.importe - self.descuento


@dataclass
class PagoDocumento:
    "Invoice paid, totally or partially"
    uuid: str
    moneda: str
    parcialidad: int
    saldo_anterior: Decimal
    pagado: Decimal
    monto: Decimal = None    # in the currency of the payment, if different
    folio: str = None
    impuestos: list = field(default_factory=list)

    @property
    def saldo_insoluto(self):
        return self.saldo_anterior - self.pagado

    @property
    def equivalencia(self):
        "Units of the currency of the invoice per unit of that of the payment"
        if self.monto is None:
            return Decimal(1)
        return money(self.pagado / self.monto, TEN)


@dataclass
class Pago:
    fecha: str               # YYYY-MM-DDThh:mm:ss
    forma_pago: str
    moneda: str = 'MXN'
    tipo_cambio: Decimal = None  # pesos per unit of `moneda`
    num_operacion: str = None
    documentos: list = field(default_factory=list)

    @property
    def monto(self):
        return sum((
                d.pagado if d.monto is None else d.monto
                for d in self.documentos), Decimal(0))


@dataclass
class Comprobante:
    emisor_rfc: str
    emisor_nombre: str
    emisor_regimen: str
    receptor_rfc: str
    receptor_nombre: str
    receptor_domicilio_fiscal: str
    receptor_regimen: str
    uso_cfdi: str
    lugar_expedicion: str
    fecha: str               # YYYY-MM-DDThh:mm:ss (local time of the issuer)
    moneda: str = 'MXN'
    tipo_cambio: Decimal = None
    tipo_comprobante: str = 'I'  # I income, E expense, P payment
    forma_pago: str = None
    metodo_pago: str = None
    serie: str = None
    folio: str = None
    exportacion: str = '01'
    condiciones_pago: str = None
    conceptos: list = field(default_factory=list)
    # Relation, e.g. credit notes (01) of the original invoice
    tipo_relacion: str = None
    uuids_relacionados: list = field(default_factory=list)
    # Global invoice or sale to the general public
    global_periodicidad: str = None
    global_meses: str = None
    global_anio: int = None
    # Foreign recipient
    residencia_fiscal: str = None
    num_reg_id_trib: str = None
    # "Impuestos Locales" 1.0 complement
    locales: list = field(default_factory=list)
    # Payment receipt complement 2.0
    pagos: list = field(default_factory=list)
    # Complements of other modules: objects with `prefix`, `namespace`,
    # `schema_location` and a method `build` that receives the parent node.
    # The order of their attributes is registered in COMPLEMENT_ATTRS.
    complementos: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Digital seal certificate (CSD)
# ---------------------------------------------------------------------------
class CSDError(ValueError):
    pass


class CSD:
    "The .cer / .key pair issued by the SAT"

    def __init__(self, cer_der, key_der, password):
        self.certificate = x509.load_der_x509_certificate(cer_der)
        if isinstance(password, str):
            password = password.encode('utf-8')
        # The .key of the SAT is an encrypted PKCS#8 DER
        self.private_key = serialization.load_der_private_key(
            key_der, password=password or None)
        self._cer_der = cer_der

    @classmethod
    def from_certificate(cls, cer_der):
        "Only the public part, to read its data"
        csd = cls.__new__(cls)
        csd.certificate = x509.load_der_x509_certificate(cer_der)
        csd.private_key = None
        csd._cer_der = cer_der
        return csd

    def check(self, rfc, now=None):
        "Raise CSDError if the certificate can not seal for `rfc`"
        now = now or dt.datetime.now(dt.timezone.utc)
        if now < self.certificate.not_valid_before_utc:
            raise CSDError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_not_yet_valid'))
        if now > self.certificate.not_valid_after_utc:
            raise CSDError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_expired',
                    date=self.certificate.not_valid_after_utc.date()))
        if self.rfc != rfc:
            raise CSDError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_rfc',
                    certificate_rfc=self.rfc, rfc=rfc))
        if (self.private_key.public_key().public_numbers()
                != self.certificate.public_key().public_numbers()):
            raise CSDError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_key'))

    @property
    def certificate_pem(self):
        return self.certificate.public_bytes(serialization.Encoding.PEM)

    def key_pem(self, password):
        "Private key in PEM, encrypted with `password`"
        return self.private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.BestAvailableEncryption(password.encode('utf-8')))

    @property
    def no_certificado(self):
        # The SAT encodes the certificate number (20 digits) as the ASCII bytes
        # of the serial: 0x3330303031... -> "30001..."
        serial = format(self.certificate.serial_number, 'x')
        if len(serial) % 2:
            serial = '0' + serial
        return bytes.fromhex(serial).decode('ascii')

    @property
    def certificado_b64(self):
        return base64.b64encode(self._cer_der).decode('ascii')

    @property
    def rfc(self):
        # x500UniqueIdentifier (2.5.4.45) contains "RFC / CURP"
        oid = x509.ObjectIdentifier('2.5.4.45')
        attrs = self.certificate.subject.get_attributes_for_oid(oid)
        if attrs:
            return attrs[0].value.split('/')[0].strip()

    def sign(self, cadena):
        signature = self.private_key.sign(
            cadena.encode('utf-8'), padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(signature).decode('ascii')


# ---------------------------------------------------------------------------
# Discounts and sales to the general public
# ---------------------------------------------------------------------------
class NegativeError(ValueError):
    "The CFDI does not allow negative amounts"


def _tax_key(tax):
    return tax.impuesto, tax.tipo_factor, tax.tasa, tax.retencion


def _apportion(total, weights):
    "Split `total` in proportion to `weights`, without losing cents"
    parts, whole = [], sum(weights)
    accumulated = previous = Decimal(0)
    for weight in weights:
        accumulated += weight
        current = money(total * accumulated / whole)
        parts.append(current - previous)
        previous = current
    return parts


def _limits(base, tasa):
    "The amounts of tax that the SAT accepts for a base of two decimals"
    half = TWO / 2
    return (
        ((base - half) * tasa).quantize(TWO, rounding=ROUND_FLOOR),
        ((base + half - Decimal('1e-12')) * tasa).quantize(
            TWO, rounding=ROUND_CEILING))


def distribute_discounts(conceptos):
    """Turn the lines with a negative amount into discounts of the others.

    Each one is shared, in proportion to their amounts, between the lines with
    the same taxes. The totals of the voucher do not change.
    """
    positives = [c for c in conceptos if c.neto >= 0]
    for negative in conceptos:
        if negative.neto >= 0:
            continue
        keys = {_tax_key(x) for x in negative.impuestos}
        targets = [
            c for c in positives
            if c.neto and {_tax_key(x) for x in c.impuestos} == keys]
        amount = -negative.neto
        if (sum(c.neto for c in targets) < amount
                or any(x.tipo_factor == 'Cuota' for x in negative.impuestos)):
            raise NegativeError(negative.descripcion)
        shares = _apportion(amount, [c.neto for c in targets])
        for tax in negative.impuestos:
            taxes = [
                next(x for x in c.impuestos if _tax_key(x) == _tax_key(tax))
                for c in targets]
            missing = (
                sum(money(x.importe) for x in taxes) + money(tax.importe))
            bases = _apportion(-money(tax.base), shares)
            for x, base in zip(taxes, bases):
                x.base = money(x.base) - base
                x.importe = money(x.base * x.tasa)
                missing -= x.importe
            # The cents of the rounding, where the SAT tolerates them
            cent = TWO.copy_sign(missing)
            for x in taxes:
                if not missing:
                    break
                lower, upper = _limits(x.base, x.tasa)
                if lower <= x.importe + cent <= upper:
                    x.importe += cent
                    missing -= cent
        for concepto, share in zip(targets, shares):
            concepto.descuento += share
    for concepto in positives:
        _drop_empty_taxes(concepto)
    return positives


def _drop_empty_taxes(concepto):
    # The SAT requires a base greater than zero
    concepto.impuestos = [x for x in concepto.impuestos if money(x.base)]
    if not concepto.impuestos:
        concepto.objeto_imp = '01'


def ticket(folio, partidas, clave='01010101', descripcion='Venta'):
    """Lines that report a sale to the general public.

    `partidas` has a list for each line of the sale: the line and what was
    returned of it, in negative. The guide of the SAT asks for one line for
    each sale. If the taxes, rounded per line, are out of the tolerance of the
    SAT for their total base, there is one for each line of the sale.
    """
    def add(conceptos):
        importe = sum((c.importe for c in conceptos), Decimal(0))
        descuento = sum((c.descuento for c in conceptos), Decimal(0))
        taxes = OrderedDict()
        for concepto in conceptos:
            for x in concepto.impuestos:
                tax = taxes.setdefault(_tax_key(x), Tax(
                        x.impuesto, x.tipo_factor, x.tasa, Decimal(0),
                        Decimal(0), retencion=x.retencion))
                tax.base += money(x.base)
                tax.importe += money(x.importe)
        if (importe < 0 or not 0 <= descuento <= importe
                or any(x.base < 0 or x.importe < 0 for x in taxes.values())):
            raise NegativeError(folio)
        concepto = Concepto(
            clave, Decimal(1), 'ACT', descripcion, importe,
            no_identificacion=folio, descuento=descuento,
            impuestos=list(taxes.values()))
        _drop_empty_taxes(concepto)
        return concepto

    def is_valid(concepto):
        return all(
            lower <= x.importe <= upper
            for x in concepto.impuestos
            for lower, upper in [_limits(x.base, x.tasa)])

    concepto = add([c for partida in partidas for c in partida])
    if not concepto.importe:
        return []
    if not is_valid(concepto):
        try:
            conceptos = [add(partida) for partida in partidas]
        except NegativeError:
            pass
        else:
            return [c for c in conceptos if c.importe]
    return [concepto]


# ---------------------------------------------------------------------------
# Generation of the XML
# ---------------------------------------------------------------------------
def _set(node, name, value):
    if value is not None and value != '':
        node.set(name, str(value))


def _c(tag):
    return '{%s}%s' % (CFDI_NS, tag)


def totals(comprobante):
    "Group the taxes at voucher level (rule of the Anexo 20)"
    subtotal = sum((c.importe for c in comprobante.conceptos), Decimal(0))
    descuento = sum((c.descuento for c in comprobante.conceptos), Decimal(0))
    traslados = OrderedDict()
    retenciones = OrderedDict()
    for concepto in comprobante.conceptos:
        for tax in concepto.impuestos:
            if tax.retencion:
                retenciones.setdefault(tax.impuesto, Decimal(0))
                retenciones[tax.impuesto] += money(tax.importe)
            else:
                key = (tax.impuesto, tax.tipo_factor,
                    None if tax.tipo_factor == 'Exento' else fmt(
                        tax.tasa, SIX))
                base, importe = traslados.get(key, (Decimal(0), Decimal(0)))
                traslados[key] = (
                    base + money(tax.base), importe + money(tax.importe))
    total_trasladados = sum(
        (i for k, (b, i) in traslados.items() if k[1] != 'Exento'),
        Decimal(0))
    total_retenidos = sum(retenciones.values(), Decimal(0))
    locales = {False: OrderedDict(), True: OrderedDict()}
    for tax in comprobante.locales:
        group = locales[tax.retencion]
        key = (tax.nombre, money(tax.tasa))
        group[key] = group.get(key, Decimal(0)) + money(tax.importe)
    total_locales = {
        k: sum(v.values(), Decimal(0)) for k, v in locales.items()}
    total = (
        subtotal - descuento + total_trasladados - total_retenidos
        + total_locales[False] - total_locales[True])
    return {
        'locales': locales,
        'total_locales': total_locales,
        'subtotal': subtotal,
        'descuento': descuento,
        'traslados': traslados,
        'retenciones': retenciones,
        'total_trasladados': total_trasladados,
        'total_retenidos': total_retenidos,
        'total': total,
        }


def _build_locales(parent, totals):
    "The implocal:ImpuestosLocales node"
    def i(tag):
        return '{%s}%s' % (LOCAL_NS, tag)

    node = etree.SubElement(parent, i('ImpuestosLocales'))
    _set(node, 'version', '1.0')
    _set(node, 'TotaldeRetenciones', fmt(totals['total_locales'][True]))
    _set(node, 'TotaldeTraslados', fmt(totals['total_locales'][False]))
    for retencion, tag, name, rate in [
            (True, 'RetencionesLocales', 'ImpLocRetenido', 'TasadeRetencion'),
            (False, 'TrasladosLocales', 'ImpLocTrasladado', 'TasadeTraslado'),
            ]:
        for (nombre, tasa), importe in totals['locales'][retencion].items():
            child = etree.SubElement(node, i(tag))
            _set(child, name, clean(nombre, 250))
            _set(child, rate, fmt(tasa))
            _set(child, 'Importe', fmt(importe))


def concepto_pago():
    "The only line allowed on a voucher of type P"
    return Concepto(
        '84111506', Decimal(1), 'ACT', 'Pago', Decimal(0), objeto_imp='01')


def prorate_taxes(xml, pagado):
    """Taxes of the stamped invoice that correspond to a payment.

    They are grouped by tax, factor and rate, in proportion to the amount paid.
    """
    root = parse(xml)
    bases = OrderedDict()
    for node in root.iterfind(
            '{*}Conceptos/{*}Concepto/{*}Impuestos/{*}*/{*}*'):
        key = (
            etree.QName(node).localname == 'Retencion',
            node.get('Impuesto'), node.get('TipoFactor'),
            Decimal(node.get('TasaOCuota') or 0))
        bases[key] = bases.get(key, Decimal(0)) + Decimal(node.get('Base'))
    share = Decimal(pagado) / Decimal(root.get('Total'))
    taxes = []
    for (retencion, impuesto, factor, tasa), base in bases.items():
        base = money(base * share, SIX)
        if base:
            taxes.append(Tax(
                    impuesto, factor, tasa, base, money(base * tasa, SIX),
                    retencion=retencion))
    return taxes


def _pago_totals(pago):
    """Taxes of the payment: withheld by tax, transferred by rate.

    They are in the currency of the payment.
    """
    retenciones, traslados = OrderedDict(), OrderedDict()
    for documento in pago.documentos:
        for x in documento.impuestos:
            if x.retencion:
                retenciones[x.impuesto] = (
                    retenciones.get(x.impuesto, Decimal(0))
                    + x.importe / documento.equivalencia)
            else:
                key = (x.impuesto, x.tipo_factor, x.tasa)
                base, importe = traslados.get(key, (Decimal(0), Decimal(0)))
                traslados[key] = (
                    base + x.base / documento.equivalencia,
                    importe + x.importe / documento.equivalencia)
    # The totals are computed from the rounded amounts
    for key, importe in retenciones.items():
        retenciones[key] = money(importe, SIX)
    for key, amounts in traslados.items():
        traslados[key] = tuple(money(a, SIX) for a in amounts)
    return retenciones, traslados


def _build_pagos(parent, pagos):
    "The pago20:Pagos node"
    def p(tag):
        return '{%s}%s' % (PAGO_NS, tag)

    node = etree.SubElement(parent, p('Pagos'))
    _set(node, 'Version', '2.0')
    totales = etree.SubElement(node, p('Totales'))
    sums = {}

    def add(name, value, rate):
        sums[name] = sums.get(name, Decimal(0)) + value * rate

    for pago in pagos:
        rate = Decimal(1)
        if pago.moneda != 'MXN':
            rate = money(pago.tipo_cambio, SIX)
        retenciones, traslados = _pago_totals(pago)
        n_pago = etree.SubElement(node, p('Pago'))
        _set(n_pago, 'FechaPago', pago.fecha)
        _set(n_pago, 'FormaDePagoP', pago.forma_pago)
        _set(n_pago, 'MonedaP', pago.moneda)
        _set(n_pago, 'TipoCambioP',
            '1' if pago.moneda == 'MXN' else fmt(rate, SIX))
        _set(n_pago, 'Monto', fmt(pago.monto))
        _set(n_pago, 'NumOperacion', clean(pago.num_operacion, 100))
        add('MontoTotalPagos', pago.monto, rate)

        # With several currencies the SAT uses 10 decimals also for the 1
        several = any(d.monto is not None for d in pago.documentos)
        for d in pago.documentos:
            n_doc = etree.SubElement(n_pago, p('DoctoRelacionado'))
            _set(n_doc, 'IdDocumento', d.uuid)
            _set(n_doc, 'Folio', clean(d.folio, 40))
            _set(n_doc, 'MonedaDR', d.moneda)
            _set(n_doc, 'EquivalenciaDR',
                fmt(d.equivalencia, TEN) if several else '1')
            _set(n_doc, 'NumParcialidad', d.parcialidad)
            _set(n_doc, 'ImpSaldoAnt', fmt(d.saldo_anterior))
            _set(n_doc, 'ImpPagado', fmt(d.pagado))
            _set(n_doc, 'ImpSaldoInsoluto', fmt(d.saldo_insoluto))
            _set(n_doc, 'ObjetoImpDR', '02' if d.impuestos else '01')
            if not d.impuestos:
                continue
            n_imp = etree.SubElement(n_doc, p('ImpuestosDR'))
            for retencion, group, tag in [
                    (True, 'RetencionesDR', 'RetencionDR'),
                    (False, 'TrasladosDR', 'TrasladoDR')]:
                taxes = [x for x in d.impuestos if x.retencion == retencion]
                if not taxes:
                    continue
                n_group = etree.SubElement(n_imp, p(group))
                for x in taxes:
                    n = etree.SubElement(n_group, p(tag))
                    _set(n, 'BaseDR', fmt(x.base, SIX))
                    _set(n, 'ImpuestoDR', x.impuesto)
                    _set(n, 'TipoFactorDR', x.tipo_factor)
                    if x.tipo_factor != 'Exento':
                        _set(n, 'TasaOCuotaDR', fmt(x.tasa, SIX))
                        _set(n, 'ImporteDR', fmt(x.importe, SIX))

        if retenciones or traslados:
            n_imp = etree.SubElement(n_pago, p('ImpuestosP'))
        if retenciones:
            n_group = etree.SubElement(n_imp, p('RetencionesP'))
            for impuesto, importe in retenciones.items():
                n = etree.SubElement(n_group, p('RetencionP'))
                _set(n, 'ImpuestoP', impuesto)
                _set(n, 'ImporteP', fmt(importe, SIX))
                add('TotalRetenciones' + IMPUESTOS[impuesto], importe, rate)
        if traslados:
            n_group = etree.SubElement(n_imp, p('TrasladosP'))
            for (impuesto, factor, tasa), (base, importe) in (
                    traslados.items()):
                n = etree.SubElement(n_group, p('TrasladoP'))
                _set(n, 'BaseP', fmt(base, SIX))
                _set(n, 'ImpuestoP', impuesto)
                _set(n, 'TipoFactorP', factor)
                if factor != 'Exento':
                    _set(n, 'TasaOCuotaP', fmt(tasa, SIX))
                    _set(n, 'ImporteP', fmt(importe, SIX))
                if impuesto != '002':
                    continue
                if factor == 'Exento':
                    add('TotalTrasladosBaseIVAExento', base, rate)
                elif factor == 'Tasa' and tasa * 100 in {0, 8, 16}:
                    name = 'IVA%d' % (tasa * 100)
                    add('TotalTrasladosBase' + name, base, rate)
                    add('TotalTrasladosImpuesto' + name, importe, rate)
    for name in _PAGO_ATTRS['Totales']:
        if name in sums:
            _set(totales, name, fmt(sums[name]))


def build(comprobante, csd=None):
    "Return the lxml tree of the voucher (without seal)"
    t = totals(comprobante)
    nsmap = {'cfdi': CFDI_NS, 'xsi': XSI_NS}
    schema_location = CFDI_SCHEMA_LOCATION
    if comprobante.pagos:
        nsmap['pago20'] = PAGO_NS
        schema_location += ' ' + PAGO_SCHEMA_LOCATION
    if comprobante.locales:
        nsmap['implocal'] = LOCAL_NS
        schema_location += ' ' + LOCAL_SCHEMA_LOCATION
    for extra in comprobante.complementos:
        nsmap[extra.prefix] = extra.namespace
        schema_location += ' ' + extra.schema_location
    # For type P the SAT requires the amounts "0" and the quantity "1", without
    # decimals
    exp, exp_unit = (
        (Decimal(1), Decimal(1)) if comprobante.tipo_comprobante == 'P'
        else (TWO, SIX))
    root = etree.Element(_c('Comprobante'), nsmap=nsmap)
    root.set('{%s}schemaLocation' % XSI_NS, schema_location)
    _set(root, 'Version', '4.0')
    _set(root, 'Serie', clean(comprobante.serie, 25))
    _set(root, 'Folio', clean(comprobante.folio, 40))
    _set(root, 'Fecha', comprobante.fecha)
    _set(root, 'FormaPago', comprobante.forma_pago)
    if csd:
        _set(root, 'NoCertificado', csd.no_certificado)
        _set(root, 'Certificado', csd.certificado_b64)
    _set(root, 'CondicionesDePago',
        clean(comprobante.condiciones_pago, 1000))
    _set(root, 'SubTotal', fmt(t['subtotal'], exp))
    if t['descuento']:
        _set(root, 'Descuento', fmt(t['descuento']))
    _set(root, 'Moneda', comprobante.moneda)
    if comprobante.moneda not in ('MXN', 'XXX'):
        _set(root, 'TipoCambio', fmt(comprobante.tipo_cambio or 1, SIX))
    _set(root, 'Total', fmt(t['total'], exp))
    _set(root, 'TipoDeComprobante', comprobante.tipo_comprobante)
    _set(root, 'Exportacion', comprobante.exportacion)
    _set(root, 'MetodoPago', comprobante.metodo_pago)
    _set(root, 'LugarExpedicion', comprobante.lugar_expedicion)

    if comprobante.global_periodicidad:
        node = etree.SubElement(root, _c('InformacionGlobal'))
        _set(node, 'Periodicidad', comprobante.global_periodicidad)
        _set(node, 'Meses', comprobante.global_meses)
        _set(node, 'Año', comprobante.global_anio)

    if comprobante.tipo_relacion and comprobante.uuids_relacionados:
        rel = etree.SubElement(root, _c('CfdiRelacionados'))
        _set(rel, 'TipoRelacion', comprobante.tipo_relacion)
        for uuid in comprobante.uuids_relacionados:
            _set(etree.SubElement(rel, _c('CfdiRelacionado')), 'UUID', uuid)

    emisor = etree.SubElement(root, _c('Emisor'))
    _set(emisor, 'Rfc', comprobante.emisor_rfc)
    _set(emisor, 'Nombre', clean(comprobante.emisor_nombre, 300))
    _set(emisor, 'RegimenFiscal', comprobante.emisor_regimen)

    receptor = etree.SubElement(root, _c('Receptor'))
    _set(receptor, 'Rfc', comprobante.receptor_rfc)
    _set(receptor, 'Nombre', clean(comprobante.receptor_nombre, 300))
    _set(receptor, 'DomicilioFiscalReceptor',
        comprobante.receptor_domicilio_fiscal)
    _set(receptor, 'ResidenciaFiscal', comprobante.residencia_fiscal)
    _set(receptor, 'NumRegIdTrib', clean(comprobante.num_reg_id_trib, 40))
    _set(receptor, 'RegimenFiscalReceptor', comprobante.receptor_regimen)
    _set(receptor, 'UsoCFDI', comprobante.uso_cfdi)

    conceptos = etree.SubElement(root, _c('Conceptos'))
    for c in comprobante.conceptos:
        node = etree.SubElement(conceptos, _c('Concepto'))
        _set(node, 'ClaveProdServ', c.clave_prod_serv)
        _set(node, 'NoIdentificacion', clean(c.no_identificacion, 100))
        _set(node, 'Cantidad', fmt(c.cantidad, exp_unit))
        _set(node, 'ClaveUnidad', c.clave_unidad)
        _set(node, 'Unidad', clean(c.unidad, 20))
        _set(node, 'Descripcion', clean(c.descripcion, 1000))
        _set(node, 'ValorUnitario', fmt(c.valor_unitario, exp_unit))
        _set(node, 'Importe', fmt(c.importe, exp))
        if c.descuento:
            _set(node, 'Descuento', fmt(c.descuento))
        _set(node, 'ObjetoImp', c.objeto_imp)
        trasl = [x for x in c.impuestos if not x.retencion]
        ret = [x for x in c.impuestos if x.retencion]
        if c.objeto_imp == '02' and (trasl or ret):
            imp = etree.SubElement(node, _c('Impuestos'))
            if trasl:
                parent = etree.SubElement(imp, _c('Traslados'))
                for x in trasl:
                    n = etree.SubElement(parent, _c('Traslado'))
                    _set(n, 'Base', fmt(x.base))
                    _set(n, 'Impuesto', x.impuesto)
                    _set(n, 'TipoFactor', x.tipo_factor)
                    if x.tipo_factor != 'Exento':
                        _set(n, 'TasaOCuota', fmt(x.tasa, SIX))
                        _set(n, 'Importe', fmt(x.importe))
            if ret:
                parent = etree.SubElement(imp, _c('Retenciones'))
                for x in ret:
                    n = etree.SubElement(parent, _c('Retencion'))
                    _set(n, 'Base', fmt(x.base))
                    _set(n, 'Impuesto', x.impuesto)
                    _set(n, 'TipoFactor', x.tipo_factor)
                    _set(n, 'TasaOCuota', fmt(x.tasa, SIX))
                    _set(n, 'Importe', fmt(x.importe))

    if t['traslados'] or t['retenciones']:
        imp = etree.SubElement(root, _c('Impuestos'))
        if t['retenciones']:
            _set(imp, 'TotalImpuestosRetenidos', fmt(t['total_retenidos']))
        if any(k[1] != 'Exento' for k in t['traslados']):
            _set(imp, 'TotalImpuestosTrasladados',
                fmt(t['total_trasladados']))
        if t['retenciones']:
            parent = etree.SubElement(imp, _c('Retenciones'))
            for impuesto, importe in t['retenciones'].items():
                n = etree.SubElement(parent, _c('Retencion'))
                _set(n, 'Impuesto', impuesto)
                _set(n, 'Importe', fmt(importe))
        if t['traslados']:
            parent = etree.SubElement(imp, _c('Traslados'))
            for (impuesto, factor, tasa), (base, importe) in (
                    t['traslados'].items()):
                n = etree.SubElement(parent, _c('Traslado'))
                _set(n, 'Base', fmt(base))
                _set(n, 'Impuesto', impuesto)
                _set(n, 'TipoFactor', factor)
                if factor != 'Exento':
                    _set(n, 'TasaOCuota', tasa)
                    _set(n, 'Importe', fmt(importe))
    if comprobante.locales or comprobante.pagos or comprobante.complementos:
        complemento = etree.SubElement(root, _c('Complemento'))
        if comprobante.locales:
            _build_locales(complemento, t)
        if comprobante.pagos:
            _build_pagos(complemento, comprobante.pagos)
        for extra in comprobante.complementos:
            extra.build(complemento)
    return root


# ---------------------------------------------------------------------------
# Original string
# ---------------------------------------------------------------------------
# Order of the attributes in cadenaoriginal_4_0.xslt of the SAT. For production
# it is better to configure the path of the official XSLT (see
# `cadena_original`).
_ATTRS = {
    'Comprobante': [
        'Version', 'Serie', 'Folio', 'Fecha', 'FormaPago', 'NoCertificado',
        'CondicionesDePago', 'SubTotal', 'Descuento', 'Moneda', 'TipoCambio',
        'Total', 'TipoDeComprobante', 'Exportacion', 'MetodoPago',
        'LugarExpedicion', 'Confirmacion'],
    'InformacionGlobal': ['Periodicidad', 'Meses', 'Año'],
    'CfdiRelacionados': ['TipoRelacion'],
    'CfdiRelacionado': ['UUID'],
    'Emisor': ['Rfc', 'Nombre', 'RegimenFiscal', 'FacAtrAdquirente'],
    'Receptor': [
        'Rfc', 'Nombre', 'DomicilioFiscalReceptor', 'ResidenciaFiscal',
        'NumRegIdTrib', 'RegimenFiscalReceptor', 'UsoCFDI'],
    'Concepto': [
        'ClaveProdServ', 'NoIdentificacion', 'Cantidad', 'ClaveUnidad',
        'Unidad', 'Descripcion', 'ValorUnitario', 'Importe', 'Descuento',
        'ObjetoImp'],
    'Concepto/Traslado': [
        'Base', 'Impuesto', 'TipoFactor', 'TasaOCuota', 'Importe'],
    'Concepto/Retencion': [
        'Base', 'Impuesto', 'TipoFactor', 'TasaOCuota', 'Importe'],
    'Comprobante/Traslado': [
        'Base', 'Impuesto', 'TipoFactor', 'TasaOCuota', 'Importe'],
    'Comprobante/Retencion': ['Impuesto', 'Importe'],
    }
# Order of the attributes in implocal.xslt
_LOCAL_ATTRS = {
    'ImpuestosLocales': ['version', 'TotaldeRetenciones', 'TotaldeTraslados'],
    'RetencionesLocales': ['ImpLocRetenido', 'TasadeRetencion', 'Importe'],
    'TrasladosLocales': ['ImpLocTrasladado', 'TasadeTraslado', 'Importe'],
    }
# Order of the attributes in Pagos20.xslt; the nodes go in the order of the XML
_PAGO_ATTRS = {
    'Pagos': ['Version'],
    'Totales': [
        'TotalRetencionesIVA', 'TotalRetencionesISR', 'TotalRetencionesIEPS',
        'TotalTrasladosBaseIVA16', 'TotalTrasladosImpuestoIVA16',
        'TotalTrasladosBaseIVA8', 'TotalTrasladosImpuestoIVA8',
        'TotalTrasladosBaseIVA0', 'TotalTrasladosImpuestoIVA0',
        'TotalTrasladosBaseIVAExento', 'MontoTotalPagos'],
    'Pago': [
        'FechaPago', 'FormaDePagoP', 'MonedaP', 'TipoCambioP', 'Monto',
        'NumOperacion', 'RfcEmisorCtaOrd', 'NomBancoOrdExt', 'CtaOrdenante',
        'RfcEmisorCtaBen', 'CtaBeneficiario', 'TipoCadPago', 'CertPago',
        'CadPago', 'SelloPago'],
    'DoctoRelacionado': [
        'IdDocumento', 'Serie', 'Folio', 'MonedaDR', 'EquivalenciaDR',
        'NumParcialidad', 'ImpSaldoAnt', 'ImpPagado', 'ImpSaldoInsoluto',
        'ObjetoImpDR'],
    'RetencionDR': [
        'BaseDR', 'ImpuestoDR', 'TipoFactorDR', 'TasaOCuotaDR', 'ImporteDR'],
    'TrasladoDR': [
        'BaseDR', 'ImpuestoDR', 'TipoFactorDR', 'TasaOCuotaDR', 'ImporteDR'],
    'RetencionP': ['ImpuestoP', 'ImporteP'],
    'TrasladoP': [
        'BaseP', 'ImpuestoP', 'TipoFactorP', 'TasaOCuotaP', 'ImporteP'],
    }
# Order of the attributes by namespace of the complement; the nodes go in the
# order of the XML
COMPLEMENT_ATTRS = {
    LOCAL_NS: _LOCAL_ATTRS,
    PAGO_NS: _PAGO_ATTRS,
    }


def _norm(value):
    return ' '.join(value.split())


def _walk_cfdi(node, parts, in_concepto=False):
    tag = etree.QName(node).localname
    if etree.QName(node).namespace != CFDI_NS:
        return
    if tag == 'Complemento':
        for complement in node:
            namespace = etree.QName(complement).namespace
            attrs = COMPLEMENT_ATTRS.get(namespace, {})
            for child in complement.iter('{%s}*' % namespace):
                for attr in attrs.get(etree.QName(child).localname, []):
                    _add(parts, child.get(attr))
        return
    if tag in ('Traslado', 'Retencion'):
        key = ('Concepto/' if in_concepto else 'Comprobante/') + tag
    else:
        key = tag
    if tag == 'Impuestos' and not in_concepto:
        # Comprobante/Impuestos: Retenciones, TotalRetenidos, Traslados,
        # TotalTrasladados
        for ret in node.iterfind('{%s}Retenciones/{%s}Retencion' % (
                    CFDI_NS, CFDI_NS)):
            _walk_cfdi(ret, parts)
        _add(parts, node.get('TotalImpuestosRetenidos'))
        for tr in node.iterfind('{%s}Traslados/{%s}Traslado' % (
                    CFDI_NS, CFDI_NS)):
            _walk_cfdi(tr, parts)
        _add(parts, node.get('TotalImpuestosTrasladados'))
        return
    for attr in _ATTRS.get(key, []):
        _add(parts, node.get(attr))
    for child in node:
        _walk_cfdi(child, parts,
            in_concepto=in_concepto or tag == 'Concepto')


def _add(parts, value):
    if value is not None:
        parts.append(_norm(value))


def cadena_original(root, xslt_path=None):
    """Return the original string of the voucher.

    If `xslt_path` is the official cadenaoriginal_4_0.xslt of the SAT (with its
    includes downloaded) it is used. Otherwise the Python implementation is
    used, which covers the Comprobante node and the complements registered in
    COMPLEMENT_ATTRS.
    """
    if xslt_path:
        transform = etree.XSLT(etree.parse(xslt_path))
        return str(transform(root))
    parts = []
    _walk_cfdi(root, parts)
    return '||' + '|'.join(parts) + '||'


def sign(root, csd, xslt_path=None):
    "Compute the original string and add the Sello attribute"
    cadena = cadena_original(root, xslt_path)
    root.set('Sello', csd.sign(cadena))
    return cadena


def to_bytes(root):
    return etree.tostring(
        root, xml_declaration=True, encoding='UTF-8', pretty_print=False)


def tfd_cadena_original(tfd):
    attrs = ['Version', 'UUID', 'FechaTimbrado', 'RfcProvCertif', 'Leyenda',
        'SelloCFD', 'NoCertificadoSAT']
    return '||' + '|'.join(
        _norm(tfd.get(a)) for a in attrs if tfd.get(a) is not None) + '||'


def parse(xml):
    return etree.fromstring(xml, etree.XMLParser(resolve_entities=False))


def read_sello(xml):
    return parse(xml).get('Sello')


def read_tfd(xml):
    "Return the data of the TimbreFiscalDigital of a stamped CFDI"
    root = parse(xml)
    tfd = root.find('.//{%s}TimbreFiscalDigital' % TFD_NS)
    if tfd is None:
        return None
    return dict(tfd.attrib)
