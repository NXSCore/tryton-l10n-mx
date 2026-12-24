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
    }
SUFFIXES = {
    'catalogo': 'CT', 'polizas': 'PL', 'auxiliar': 'XC',
    ('balanza', 'N'): 'BN', ('balanza', 'C'): 'BC',
    }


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
class Transaccion:
    cuenta: Cuenta
    concepto: str
    debe: Decimal
    haber: Decimal
    comprobantes: list = field(default_factory=list)


@dataclass
class Poliza:
    numero: str
    fecha: object            # datetime.date
    concepto: str
    transacciones: list = field(default_factory=list)


def _amount(value):
    return str(
        Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _text(value, size):
    return ' '.join(str(value or '').split())[:size].strip()


def _set(node, name, value):
    if value is not None and value != '':
        node.set(name, str(value))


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
                currency = {}
                if c.moneda != 'MXN':
                    currency['Moneda'] = c.moneda
                    currency['TipCamb'] = Decimal(c.tipo_cambio).quantize(
                        Decimal('0.00001'))
                if c.uuid:
                    doc.add(n, 'CompNal', UUID_CFDI=c.uuid, RFC=c.rfc,
                        MontoTotal=_amount(c.total), **currency)
                else:
                    doc.add(n, 'CompExt',
                        NumFactExt=_text(c.folio_extranjero, 36),
                        TaxID=_text(c.tax_id, 30),
                        MontoTotal=_amount(c.total), **currency)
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
