# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Construcción, cadena original y sellado de CFDI 4.0.

Este módulo NO depende de Tryton: recibe estructuras de datos simples y
devuelve bytes XML. Así se puede probar de forma aislada y reutilizar.
"""
import base64
import datetime as dt
from collections import OrderedDict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

CFDI_NS = 'http://www.sat.gob.mx/cfd/4'
XSI_NS = 'http://www.w3.org/2001/XMLSchema-instance'
TFD_NS = 'http://www.sat.gob.mx/TimbreFiscalDigital'
CFDI_SCHEMA_LOCATION = (
    'http://www.sat.gob.mx/cfd/4 '
    'http://www.sat.gob.mx/sitio_internet/cfd/4/cfdv40.xsd')
TFD_SCHEMA_LOCATION = (
    'http://www.sat.gob.mx/TimbreFiscalDigital '
    'http://www.sat.gob.mx/sitio_internet/cfd/TimbreFiscalDigital/'
    'TimbreFiscalDigitalv11.xsd')

TWO = Decimal('0.01')
SIX = Decimal('0.000001')


def money(value, exp=TWO):
    return Decimal(value).quantize(exp, rounding=ROUND_HALF_UP)


def fmt(value, exp=TWO):
    return str(money(value, exp))


def clean(value, size):
    """Texto libre admitido por el XSD del SAT.

    El carácter | separa los campos de la cadena original y no se permite
    dentro de los atributos.
    """
    if value is None:
        return None
    return ' '.join(str(value).replace('|', '/').split())[:size].strip()


# ---------------------------------------------------------------------------
# Estructuras de entrada
# ---------------------------------------------------------------------------
@dataclass
class Tax:
    impuesto: str            # 001 ISR, 002 IVA, 003 IEPS
    tipo_factor: str         # Tasa, Cuota, Exento
    tasa: Decimal            # siempre positiva, p. ej. 0.160000
    base: Decimal
    importe: Decimal         # positivo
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
    impuestos: list = field(default_factory=list)

    @property
    def importe(self):
        return money(self.cantidad * self.valor_unitario)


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
    fecha: str               # AAAA-MM-DDThh:mm:ss (hora local del emisor)
    moneda: str = 'MXN'
    tipo_cambio: Decimal = None
    tipo_comprobante: str = 'I'  # I ingreso, E egreso
    forma_pago: str = None
    metodo_pago: str = None
    serie: str = None
    folio: str = None
    exportacion: str = '01'
    condiciones_pago: str = None
    conceptos: list = field(default_factory=list)
    # Relación, p. ej. notas de crédito (01) contra la factura origen
    tipo_relacion: str = None
    uuids_relacionados: list = field(default_factory=list)
    # Factura global o venta a público en general
    global_periodicidad: str = None
    global_meses: str = None
    global_anio: int = None
    # Receptor extranjero
    residencia_fiscal: str = None
    num_reg_id_trib: str = None


# ---------------------------------------------------------------------------
# Certificado de Sello Digital (CSD)
# ---------------------------------------------------------------------------
class CSDError(ValueError):
    pass


class CSD:
    "Par .cer / .key emitido por el SAT"

    def __init__(self, cer_der, key_der, password):
        self.certificate = x509.load_der_x509_certificate(cer_der)
        if isinstance(password, str):
            password = password.encode('utf-8')
        # El .key del SAT es PKCS#8 DER cifrado
        self.private_key = serialization.load_der_private_key(
            key_der, password=password or None)
        self._cer_der = cer_der

    @classmethod
    def from_certificate(cls, cer_der):
        "Solo la parte pública, para consultar sus datos"
        csd = cls.__new__(cls)
        csd.certificate = x509.load_der_x509_certificate(cer_der)
        csd.private_key = None
        csd._cer_der = cer_der
        return csd

    def check(self, rfc, now=None):
        "Lanza CSDError si el certificado no puede sellar por `rfc`"
        now = now or dt.datetime.now(dt.timezone.utc)
        if now < self.certificate.not_valid_before_utc:
            raise CSDError("El certificado CSD todavía no es vigente")
        if now > self.certificate.not_valid_after_utc:
            raise CSDError("El certificado CSD venció el %s" % (
                    self.certificate.not_valid_after_utc.date()))
        if self.rfc != rfc:
            raise CSDError(
                "El certificado CSD es del RFC %s, no de %s" % (
                    self.rfc, rfc))
        if (self.private_key.public_key().public_numbers()
                != self.certificate.public_key().public_numbers()):
            raise CSDError("La llave privada no corresponde al certificado")

    @property
    def certificate_pem(self):
        return self.certificate.public_bytes(serialization.Encoding.PEM)

    def key_pem(self, password):
        "Llave privada en PEM, cifrada con `password`"
        return self.private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.BestAvailableEncryption(password.encode('utf-8')))

    @property
    def no_certificado(self):
        # El SAT codifica el número de certificado (20 dígitos) como los
        # bytes ASCII del serial: 0x3330303031... -> "30001..."
        serial = format(self.certificate.serial_number, 'x')
        if len(serial) % 2:
            serial = '0' + serial
        return bytes.fromhex(serial).decode('ascii')

    @property
    def certificado_b64(self):
        return base64.b64encode(self._cer_der).decode('ascii')

    @property
    def rfc(self):
        # x500UniqueIdentifier (2.5.4.45) contiene "RFC / CURP"
        oid = x509.ObjectIdentifier('2.5.4.45')
        attrs = self.certificate.subject.get_attributes_for_oid(oid)
        if attrs:
            return attrs[0].value.split('/')[0].strip()

    def sign(self, cadena):
        signature = self.private_key.sign(
            cadena.encode('utf-8'), padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(signature).decode('ascii')


# ---------------------------------------------------------------------------
# Generación del XML
# ---------------------------------------------------------------------------
def _set(node, name, value):
    if value is not None and value != '':
        node.set(name, str(value))


def _c(tag):
    return '{%s}%s' % (CFDI_NS, tag)


def totals(comprobante):
    "Agrupa impuestos a nivel comprobante (regla del Anexo 20)"
    subtotal = sum((c.importe for c in comprobante.conceptos), Decimal(0))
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
    total = subtotal + total_trasladados - total_retenidos
    return {
        'subtotal': subtotal,
        'traslados': traslados,
        'retenciones': retenciones,
        'total_trasladados': total_trasladados,
        'total_retenidos': total_retenidos,
        'total': total,
        }


def build(comprobante, csd=None):
    "Devuelve el árbol lxml del comprobante (sin sello)"
    t = totals(comprobante)
    root = etree.Element(_c('Comprobante'), nsmap={
            'cfdi': CFDI_NS, 'xsi': XSI_NS})
    root.set('{%s}schemaLocation' % XSI_NS, CFDI_SCHEMA_LOCATION)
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
    _set(root, 'SubTotal', fmt(t['subtotal']))
    _set(root, 'Moneda', comprobante.moneda)
    if comprobante.moneda not in ('MXN', 'XXX'):
        _set(root, 'TipoCambio', fmt(comprobante.tipo_cambio or 1, SIX))
    _set(root, 'Total', fmt(t['total']))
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
        _set(node, 'Cantidad', fmt(c.cantidad, SIX))
        _set(node, 'ClaveUnidad', c.clave_unidad)
        _set(node, 'Unidad', clean(c.unidad, 20))
        _set(node, 'Descripcion', clean(c.descripcion, 1000))
        _set(node, 'ValorUnitario', fmt(c.valor_unitario, SIX))
        _set(node, 'Importe', fmt(c.importe))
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
    return root


# ---------------------------------------------------------------------------
# Cadena original
# ---------------------------------------------------------------------------
# Orden de atributos según cadenaoriginal_4_0.xslt del SAT.  Para producción
# se recomienda configurar la ruta del XSLT oficial (ver `cadena_original`).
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


def _norm(value):
    return ' '.join(value.split())


def _walk_cfdi(node, parts, in_concepto=False):
    tag = etree.QName(node).localname
    if etree.QName(node).namespace != CFDI_NS:
        return
    if tag == 'Complemento':
        return
    if tag in ('Traslado', 'Retencion'):
        key = ('Concepto/' if in_concepto else 'Comprobante/') + tag
    else:
        key = tag
    if tag == 'Impuestos' and not in_concepto:
        # Comprobante/Impuestos: Retenciones, TotalRetenidos,
        # Traslados, TotalTrasladados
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
    """Cadena original del comprobante.

    Si `xslt_path` apunta al cadenaoriginal_4_0.xslt oficial del SAT (y sus
    includes descargados localmente) se usa; si no, se usa la
    implementación en Python, suficiente para el nodo Comprobante sin
    complementos.
    """
    if xslt_path:
        transform = etree.XSLT(etree.parse(xslt_path))
        return str(transform(root))
    parts = []
    _walk_cfdi(root, parts)
    return '||' + '|'.join(parts) + '||'


def sign(root, csd, xslt_path=None):
    "Calcula la cadena original y agrega el atributo Sello"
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
    "Extrae los datos del TimbreFiscalDigital de un CFDI timbrado"
    root = parse(xml)
    tfd = root.find('.//{%s}TimbreFiscalDigital' % TFD_NS)
    if tfd is None:
        return None
    return dict(tfd.attrib)
