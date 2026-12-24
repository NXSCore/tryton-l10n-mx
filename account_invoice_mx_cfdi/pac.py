# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Proveedores Autorizados de Certificación (PAC).

Cada PAC implementa `stamp(xml) -> xml timbrado` y
`cancel(uuid, rfc_emisor, motivo, folio_sustitucion) -> estado`.
Solo se incluye un PAC de demostración que simula el timbrado localmente;
agregar un PAC real (Finkok, SW Sapien, Facturama, Diverza, ...) consiste
en registrar otra clase en `PACS`.
"""
import base64
import datetime as dt
import hashlib
import uuid as uuidlib
from zoneinfo import ZoneInfo

from lxml import etree

from . import cfdi

PACS = {}


class PACError(Exception):
    pass


def register(name):
    def decorator(cls):
        PACS[name] = cls
        return cls
    return decorator


def get_pac(name, **config):
    try:
        return PACS[name](**config)
    except KeyError:
        raise PACError("PAC desconocido: %s" % name)


class PAC:
    def __init__(self, username=None, password=None, test=True):
        self.username = username
        self.password = password
        self.test = test

    def stamp(self, xml):
        raise NotImplementedError

    def cancel(self, uuid, rfc_emisor, motivo, folio_sustitucion=None):
        raise NotImplementedError


@register('demo')
class DemoPAC(PAC):
    """PAC simulado: valida mínimamente y agrega un TimbreFiscalDigital
    ficticio. NO tiene validez fiscal."""
    rfc_prov_certif = 'SPR190613I52'
    no_certificado_sat = '00001000000000000000'

    def stamp(self, xml):
        root = etree.fromstring(xml)
        if not root.get('Sello'):
            raise PACError("El comprobante no está sellado")
        if root.get('Version') != '4.0':
            raise PACError("Solo se acepta CFDI 4.0")
        complemento = root.find('{%s}Complemento' % cfdi.CFDI_NS)
        if complemento is None:
            complemento = etree.SubElement(
                root, '{%s}Complemento' % cfdi.CFDI_NS)
        elif complemento.find(
                '{%s}TimbreFiscalDigital' % cfdi.TFD_NS) is not None:
            raise PACError("El comprobante ya está timbrado")
        tfd = etree.SubElement(
            complemento, '{%s}TimbreFiscalDigital' % cfdi.TFD_NS,
            nsmap={'tfd': cfdi.TFD_NS, 'xsi': cfdi.XSI_NS})
        tfd.set('{%s}schemaLocation' % cfdi.XSI_NS, cfdi.TFD_SCHEMA_LOCATION)
        now = dt.datetime.now(ZoneInfo('America/Mexico_City'))
        tfd.set('Version', '1.1')
        tfd.set('UUID', str(uuidlib.uuid4()).upper())
        tfd.set('FechaTimbrado', now.strftime('%Y-%m-%dT%H:%M:%S'))
        tfd.set('RfcProvCertif', self.rfc_prov_certif)
        tfd.set('Leyenda', 'DEMO SIN VALIDEZ FISCAL')
        tfd.set('SelloCFD', root.get('Sello'))
        tfd.set('NoCertificadoSAT', self.no_certificado_sat)
        digest = hashlib.sha256(
            cfdi.tfd_cadena_original(tfd).encode('utf-8')).digest()
        tfd.set('SelloSAT', base64.b64encode(digest * 8).decode('ascii'))
        return cfdi.to_bytes(root)

    def cancel(self, uuid, rfc_emisor, motivo, folio_sustitucion=None):
        if motivo == '01' and not folio_sustitucion:
            raise PACError(
                "El motivo 01 requiere el UUID que sustituye al CFDI")
        # Un PAC real puede responder 'cancelled' o 'pending' (cuando el
        # receptor debe aceptar la cancelación).
        return 'cancelled'


@register('finkok')
class FinkokPAC(PAC):
    """Esqueleto para un PAC real (SOAP).

    Endpoints de pruebas:
      https://demo-facturacion.finkok.com/servicios/soap/stamp.wsdl
      https://demo-facturacion.finkok.com/servicios/soap/cancel.wsdl
    Se deja sin implementar a propósito: requiere cuenta y credenciales.
    """

    def stamp(self, xml):
        raise PACError("PAC Finkok no implementado en el demo")

    def cancel(self, uuid, rfc_emisor, motivo, folio_sustitucion=None):
        raise PACError("PAC Finkok no implementado en el demo")
