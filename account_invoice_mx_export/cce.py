# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Foreign trade complement 2.0 (Comercio Exterior) of the CFDI.

This file does not use the database, like `cfdi` of account_invoice_mx_cfdi.
"""
from dataclasses import dataclass, field
from decimal import Decimal

from lxml import etree

from trytond.modules.account_invoice_mx_cfdi import cfdi
from trytond.modules.account_invoice_mx_cfdi.cfdi import (
    SIX, _set, clean, fmt, money)

NAMESPACE = 'http://www.sat.gob.mx/ComercioExterior20'
SERVICIO = '99'
THREE = Decimal('0.001')

_DOMICILIO = [
    'Calle', 'NumeroExterior', 'NumeroInterior', 'Colonia', 'Localidad',
    'Referencia', 'Municipio', 'Estado', 'Pais', 'CodigoPostal']
# Order of the attributes in ComercioExterior20.xslt
cfdi.COMPLEMENT_ATTRS[NAMESPACE] = {
    'ComercioExterior': [
        'Version', 'MotivoTraslado', 'ClaveDePedimento', 'CertificadoOrigen',
        'NumCertificadoOrigen', 'NumeroExportadorConfiable', 'Incoterm',
        'Observaciones', 'TipoCambioUSD', 'TotalUSD'],
    'Emisor': ['Curp'],
    'Receptor': ['NumRegIdTrib'],
    'Destinatario': ['NumRegIdTrib', 'Nombre'],
    'Domicilio': _DOMICILIO,
    'Mercancia': [
        'NoIdentificacion', 'FraccionArancelaria', 'CantidadAduana',
        'UnidadAduana', 'ValorUnitarioAduana', 'ValorDolares'],
    }


@dataclass
class Domicilio:
    calle: str
    estado: str
    pais: str
    codigo_postal: str
    numero_exterior: str = None
    numero_interior: str = None
    localidad: str = None
    municipio: str = None

    def build(self, parent):
        node = etree.SubElement(parent, _tag('Domicilio'))
        _set(node, 'Calle', clean(self.calle, 100))
        _set(node, 'NumeroExterior', clean(self.numero_exterior, 55))
        _set(node, 'NumeroInterior', clean(self.numero_interior, 55))
        _set(node, 'Localidad', clean(self.localidad, 120))
        _set(node, 'Municipio', clean(self.municipio, 120))
        _set(node, 'Estado', clean(self.estado, 30))
        _set(node, 'Pais', self.pais)
        _set(node, 'CodigoPostal', clean(self.codigo_postal, 12))


@dataclass
class Destinatario:
    nombre: str
    domicilio: Domicilio
    num_reg_id_trib: str = None


@dataclass
class Mercancia:
    no_identificacion: str
    unidad: str              # c_UnidadAduana
    cantidad: Decimal        # in `unidad`
    valor: Decimal           # in dollars
    fraccion: str = None     # not for the services

    @property
    def valor_unitario(self):
        return money(self.valor / self.cantidad, SIX)


@dataclass
class ComercioExterior:
    emisor: Domicilio
    receptor: Domicilio
    tipo_cambio_usd: Decimal
    incoterm: str
    curp: str = None
    num_reg_id_trib: str = None
    num_certificado_origen: str = None
    num_exportador_confiable: str = None
    observaciones: str = None
    destinatario: Destinatario = None
    mercancias: list = field(default_factory=list)

    prefix = 'cce20'
    namespace = NAMESPACE
    schema_location = (
        'http://www.sat.gob.mx/ComercioExterior20 '
        'http://www.sat.gob.mx/sitio_internet/cfd/ComercioExterior20/'
        'ComercioExterior20.xsd')

    @property
    def total(self):
        return sum((m.valor for m in self.mercancias), Decimal(0))

    def build(self, parent):
        node = etree.SubElement(parent, _tag('ComercioExterior'))
        _set(node, 'Version', '2.0')
        _set(node, 'ClaveDePedimento', 'A1')
        _set(node, 'CertificadoOrigen', (
                '1' if self.num_certificado_origen else '0'))
        _set(node, 'NumCertificadoOrigen',
            clean(self.num_certificado_origen, 40))
        _set(node, 'NumeroExportadorConfiable',
            clean(self.num_exportador_confiable, 50))
        _set(node, 'Incoterm', self.incoterm)
        _set(node, 'Observaciones', clean(self.observaciones, 300))
        _set(node, 'TipoCambioUSD', fmt(self.tipo_cambio_usd, SIX))
        _set(node, 'TotalUSD', fmt(self.total))

        emisor = etree.SubElement(node, _tag('Emisor'))
        _set(emisor, 'Curp', self.curp)
        self.emisor.build(emisor)
        receptor = etree.SubElement(node, _tag('Receptor'))
        _set(receptor, 'NumRegIdTrib', self.num_reg_id_trib)
        self.receptor.build(receptor)
        if self.destinatario:
            child = etree.SubElement(node, _tag('Destinatario'))
            _set(child, 'NumRegIdTrib', self.destinatario.num_reg_id_trib)
            _set(child, 'Nombre', clean(self.destinatario.nombre, 300))
            self.destinatario.domicilio.build(child)

        mercancias = etree.SubElement(node, _tag('Mercancias'))
        for m in self.mercancias:
            child = etree.SubElement(mercancias, _tag('Mercancia'))
            _set(child, 'NoIdentificacion', clean(m.no_identificacion, 100))
            _set(child, 'FraccionArancelaria', m.fraccion)
            _set(child, 'CantidadAduana', fmt(m.cantidad, THREE))
            _set(child, 'UnidadAduana', m.unidad)
            _set(child, 'ValorUnitarioAduana', fmt(m.valor_unitario, SIX))
            _set(child, 'ValorDolares', fmt(m.valor))


def _tag(name):
    return '{%s}%s' % (NAMESPACE, name)


def group(mercancias):
    "Add up the goods with the same product and tariff code"
    result = {}
    for m in mercancias:
        key = m.no_identificacion, m.fraccion, m.unidad
        if key in result:
            result[key].cantidad += m.cantidad
            result[key].valor += m.valor
        else:
            result[key] = m
    return list(result.values())
