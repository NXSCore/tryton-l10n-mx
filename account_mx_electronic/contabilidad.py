# This file is part of account_mx_electronic.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""XML files of the electronic accounting (Anexo 24, version 1.3).

This file does not use the database: it receives plain data and returns bytes.
Each file is validated against the schema of the SAT before it is returned.
"""
import io
import os
import zipfile
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from lxml import etree

BASE = 'http://www.sat.gob.mx/esquemas/ContabilidadE/1_3/'
XSI_NS = 'http://www.w3.org/2001/XMLSchema-instance'
DATA = os.path.join(os.path.dirname(__file__), 'data')
# type: (folder of the schema, prefix, root element)
SCHEMAS = {
    'catalogo': ('CatalogoCuentas', 'catalogocuentas', 'Catalogo'),
    'balanza': ('BalanzaComprobacion', 'BCE', 'Balanza'),
    'polizas': ('PolizasPeriodo', 'PLZ', 'Polizas'),
    'auxiliar': ('AuxiliarCtas', 'AuxiliarCtas', 'AuxiliarCtas'),
    'folios': ('AuxiliarFolios', 'RepAux', 'RepAuxFol'),
    }
SUFFIXES = {
    'catalogo': 'CT', 'polizas': 'PL', 'auxiliar': 'XC',
    'folios': 'XF',
    ('balanza', 'N'): 'BN', ('balanza', 'C'): 'BC',
    }
# Catalogs of the Anexo 24, they are not updated with those of the CFDI
METODOS_PAGO = {*('%02d' % i for i in range(1, 18)), '98', '99'}
OTRO_METODO = '99'
OTRO_BANCO = '999'
BANCOS = set("""
    002 006 009 012 014 019 021 030 032 036 037 042 044 058 059 060 062 072
    102 103 106 108 110 112 113 116 124 126 127 128 129 130 131 132 133 134
    135 136 137 138 139 140 141 143 145 156 166 168 600 601 602 605 606 607
    608 610 614 615 616 617 618 619 620 621 622 623 626 627 628 629 630 631
    632 633 634 636 637 638 640 642 646 647 648 649 651 652 653 655 656 659
    670 901 902 999
    """.split())


class SchemaError(ValueError):
    "The XML does not comply with the schema of the SAT"


@dataclass
class Cuenta:
    numero: str
    nombre: str
    naturaleza: str          # D debit, A credit
    codigo_agrupador: str = None
    nivel: int = 1
    padre: str = None
    # Debits and credits cumulated before the period and in the period
    debe_inicial: Decimal = Decimal(0)
    haber_inicial: Decimal = Decimal(0)
    debe: Decimal = Decimal(0)
    haber: Decimal = Decimal(0)

    def _saldo(self, debe, haber):
        saldo = debe - haber
        return saldo if self.naturaleza == 'D' else -saldo

    @property
    def saldo_inicial(self):
        return self._saldo(self.debe_inicial, self.haber_inicial)

    @property
    def saldo_final(self):
        return self._saldo(
            self.debe_inicial + self.debe, self.haber_inicial + self.haber)

    @property
    def activa(self):
        "Whether it has balance or moves"
        return bool(self.saldo_inicial or self.debe or self.haber)


@dataclass
class Comprobante:
    "CFDI, or foreign invoice, that supports a transaction"
    total: Decimal
    uuid: str = None
    rfc: str = None
    folio_extranjero: str = None
    tax_id: str = None
    moneda: str = 'MXN'
    tipo_cambio: Decimal = None


@dataclass
class CuentaBancaria:
    numero: str = None
    banco: str = None        # Code of the SAT
    banco_extranjero: str = None

    @property
    def banco_sat(self):
        "The newer banks are not on the catalog of the Anexo 24"
        if self.banco:
            return self.banco if self.banco in BANCOS else OTRO_BANCO


@dataclass
class Pago:
    "How the money of a transaction was received or paid"
    metodo: str              # c_FormaPago of the CFDI
    fecha: object            # datetime.date
    monto: Decimal
    beneficiario: str
    rfc: str
    origen: CuentaBancaria = field(default_factory=CuentaBancaria)
    destino: CuentaBancaria = field(default_factory=CuentaBancaria)
    num_cheque: str = None
    moneda: str = 'MXN'
    tipo_cambio: Decimal = None

    @property
    def metodo_sat(self):
        return self.metodo if self.metodo in METODOS_PAGO else OTRO_METODO

    @property
    def completo(self):
        "Whether it has the data required by the schema"
        if not (self.beneficiario and self.rfc):
            return False
        if self.metodo == '02':
            return bool(
                self.num_cheque and self.origen.numero and self.origen.banco)
        elif self.metodo == '03':
            return bool(
                self.origen.banco
                and self.destino.numero and self.destino.banco)
        return True


@dataclass
class Transaccion:
    cuenta: Cuenta
    concepto: str
    debe: Decimal
    haber: Decimal
    comprobantes: list = field(default_factory=list)
    pago: Pago = None


@dataclass
class Poliza:
    numero: str
    fecha: object            # datetime.date
    concepto: str
    transacciones: list = field(default_factory=list)
    metodo_pago: str = None  # Of the Anexo 24

    @property
    def comprobantes(self):
        "Those of its transactions, only once"
        result = []
        for transaccion in self.transacciones:
            for comprobante in transaccion.comprobantes:
                if comprobante not in result:
                    result.append(comprobante)
        return result


def _amount(value):
    return str(
        Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _text(value, size):
    return ' '.join(str(value or '').split())[:size].strip()


def _set(node, name, value):
    if value is not None and value != '':
        node.set(name, str(value))


def _currency(value):
    if value.moneda == 'MXN':
        return {}
    return {
        'Moneda': value.moneda,
        'TipCamb': Decimal(value.tipo_cambio).quantize(Decimal('0.00001')),
        }


class _Document:
    def __init__(self, tipo, rfc, anio, mes, **attributes):
        self.folder, prefix, root = SCHEMAS[tipo]
        self.ns = BASE + self.folder
        self.root = etree.Element(
            self.tag(root), nsmap={prefix: self.ns, 'xsi': XSI_NS})
        self.root.set(
            '{%s}schemaLocation' % XSI_NS,
            '%s %s/%s_1_3.xsd' % (self.ns, self.ns, self.folder))
        _set(self.root, 'Version', '1.3')
        _set(self.root, 'RFC', rfc)
        _set(self.root, 'Mes', '%02d' % mes)
        _set(self.root, 'Anio', anio)
        for name, value in attributes.items():
            _set(self.root, name, value)

    def tag(self, name):
        return '{%s}%s' % (self.ns, name)

    def add(self, parent, name, **attributes):
        node = etree.SubElement(parent, self.tag(name))
        for key, value in attributes.items():
            _set(node, key, value)
        return node

    def to_bytes(self):
        validate(self.root, self.folder)
        return etree.tostring(
            self.root, xml_declaration=True, encoding='UTF-8')


class _LocalResolver(etree.Resolver):
    "Use the included copy of the imported schemas"
    def resolve(self, url, public_id, context):
        path = os.path.join(DATA, os.path.basename(url))
        if os.path.exists(path):
            return self.resolve_filename(path, context)


def validate(root, folder):
    parser = etree.XMLParser(no_network=True)
    parser.resolvers.add(_LocalResolver())
    schema = etree.XMLSchema(etree.parse(
            os.path.join(DATA, folder + '_1_3.xsd'), parser))
    if not schema.validate(root):
        raise SchemaError('\n'.join(
                dict.fromkeys(e.message for e in schema.error_log[:5])))


def catalogo(rfc, anio, mes, cuentas):
    doc = _Document('catalogo', rfc, anio, mes)
    for c in cuentas:
        doc.add(doc.root, 'Ctas',
            CodAgrup=c.codigo_agrupador,
            NumCta=_text(c.numero, 100),
            Desc=_text(c.nombre, 400),
            SubCtaDe=_text(c.padre, 100),
            Nivel=c.nivel,
            Natur=c.naturaleza)
    return doc.to_bytes()


def balanza(rfc, anio, mes, cuentas, tipo_envio='N', fecha_modificacion=None):
    doc = _Document('balanza', rfc, anio, mes, TipoEnvio=tipo_envio,
        FechaModBal=fecha_modificacion if tipo_envio == 'C' else None)
    for c in cuentas:
        doc.add(doc.root, 'Ctas',
            NumCta=_text(c.numero, 100),
            SaldoIni=_amount(c.saldo_inicial),
            Debe=_amount(c.debe),
            Haber=_amount(c.haber),
            SaldoFin=_amount(c.saldo_final))
    return doc.to_bytes()


def polizas(rfc, anio, mes, polizas, tipo_solicitud, num_orden=None,
        num_tramite=None):
    doc = _Document('polizas', rfc, anio, mes,
        TipoSolicitud=tipo_solicitud, NumOrden=num_orden,
        NumTramite=num_tramite)
    for p in polizas:
        node = doc.add(doc.root, 'Poliza',
            NumUnIdenPol=_text(p.numero, 50),
            Fecha=p.fecha.isoformat(),
            Concepto=_text(p.concepto, 300))
        for t in p.transacciones:
            n = doc.add(node, 'Transaccion',
                NumCta=_text(t.cuenta.numero, 100),
                DesCta=_text(t.cuenta.nombre, 100),
                Concepto=_text(t.concepto or p.concepto, 200),
                Debe=_amount(t.debe),
                Haber=_amount(t.haber))
            # The schema requires the national ones first
            for c in sorted(t.comprobantes, key=lambda c: not c.uuid):
                if c.uuid:
                    doc.add(n, 'CompNal', UUID_CFDI=c.uuid, RFC=c.rfc,
                        MontoTotal=_amount(c.total), **_currency(c))
                else:
                    doc.add(n, 'CompExt',
                        NumFactExt=_text(c.folio_extranjero, 36),
                        TaxID=_text(c.tax_id, 30),
                        MontoTotal=_amount(c.total), **_currency(c))
            if t.pago:
                _pago(doc, n, t.pago)
    return doc.to_bytes()


def _pago(doc, node, pago):
    values = {
        'Fecha': pago.fecha.isoformat(),
        'Benef': _text(pago.beneficiario, 300),
        'RFC': pago.rfc,
        'Monto': _amount(pago.monto),
        **_currency(pago),
        }
    origen, destino = pago.origen, pago.destino
    if pago.metodo == '02':
        doc.add(node, 'Cheque',
            Num=_text(pago.num_cheque, 20),
            BanEmisNal=origen.banco_sat,
            BanEmisExt=_text(origen.banco_extranjero, 150),
            CtaOri=_text(origen.numero, 50), **values)
    elif pago.metodo == '03':
        doc.add(node, 'Transferencia',
            CtaOri=_text(origen.numero, 50),
            BancoOriNal=origen.banco_sat,
            BancoOriExt=_text(origen.banco_extranjero, 150),
            CtaDest=_text(destino.numero, 50),
            BancoDestNal=destino.banco_sat,
            BancoDestExt=_text(destino.banco_extranjero, 150), **values)
    else:
        doc.add(node, 'OtrMetodoPago', MetPagoPol=pago.metodo_sat, **values)


def folios(rfc, anio, mes, polizas, tipo_solicitud, num_orden=None,
        num_tramite=None):
    "Vouchers of each journal entry"
    doc = _Document('folios', rfc, anio, mes,
        TipoSolicitud=tipo_solicitud, NumOrden=num_orden,
        NumTramite=num_tramite)
    for p in polizas:
        comprobantes = p.comprobantes
        if not comprobantes:
            continue
        node = doc.add(doc.root, 'DetAuxFol',
            NumUnIdenPol=_text(p.numero, 50),
            Fecha=p.fecha.isoformat())
        for c in sorted(comprobantes, key=lambda c: not c.uuid):
            values = {
                'MontoTotal': _amount(c.total),
                'MetPagoAux': p.metodo_pago,
                **_currency(c),
                }
            if c.uuid:
                doc.add(node, 'ComprNal',
                    UUID_CFDI=c.uuid, RFC=c.rfc, **values)
            else:
                doc.add(node, 'ComprExt',
                    NumFactExt=_text(c.folio_extranjero, 36),
                    TaxID=_text(c.tax_id, 30), **values)
    return doc.to_bytes()


def auxiliar(rfc, anio, mes, cuentas, polizas, tipo_solicitud,
        num_orden=None, num_tramite=None):
    doc = _Document('auxiliar', rfc, anio, mes,
        TipoSolicitud=tipo_solicitud, NumOrden=num_orden,
        NumTramite=num_tramite)
    details = {}
    for p in polizas:
        for t in p.transacciones:
            details.setdefault(t.cuenta.numero, []).append((p, t))
    for c in cuentas:
        if c.numero not in details:
            continue
        node = doc.add(doc.root, 'Cuenta',
            NumCta=_text(c.numero, 100),
            DesCta=_text(c.nombre, 100),
            SaldoIni=_amount(c.saldo_inicial),
            SaldoFin=_amount(c.saldo_final))
        for p, t in details[c.numero]:
            doc.add(node, 'DetalleAux',
                Fecha=p.fecha.isoformat(),
                NumUnIdenPol=_text(p.numero, 50),
                Concepto=_text(t.concepto or p.concepto, 200),
                Debe=_amount(t.debe),
                Haber=_amount(t.haber))
    return doc.to_bytes()


def nombre(tipo, rfc, anio, mes, tipo_envio='N'):
    """Name required by the SAT, without extension: RFC, year, month and
    type
    """
    key = (tipo, tipo_envio) if tipo == 'balanza' else tipo
    return '%s%04d%02d%s' % (rfc, anio, mes, SUFFIXES[key])


def comprimir(name, xml):
    "ZIP with a single XML of the same name"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name + '.xml', xml)
    return buffer.getvalue()
