# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Authorized certification providers (PAC).

Each PAC implements:

- `stamp(xml) -> bytes`: the stamped XML. Calling it again with the same XML
  must return the same stamp, not a new one.
- `cancel(csd, uuid, rfc_emisor, motivo, folio_sustitucion)`: returns
  'cancelled' or 'pending'.
- `status(uuid, rfc_emisor, rfc_receptor, total)`: returns 'stamped',
  'pending', 'rejected', 'not_cancelable', 'cancelled' or 'unknown'.

`PACRejected` means that the PAC answered and rejected the request; any other
`PACError` is temporary and can be retried.
"""
import base64
import datetime as dt
import hashlib
import http.client
import urllib.error
import urllib.request
import uuid as uuidlib
from zoneinfo import ZoneInfo

from lxml import etree

from trytond.i18n import gettext

from . import cfdi

PACS = {}
TIMEOUT = 45


class PACError(Exception):
    "There was no usable response from the PAC"


class PACRejected(PACError):
    "The PAC rejected the request"


def register(name):
    def decorator(cls):
        PACS[name] = cls
        return cls
    return decorator


def get_pac(name, **config):
    if name not in PACS:
        raise PACError("Unknown PAC: %s" % name)
    return PACS[name](**config)


class PAC:
    def __init__(self, username=None, password=None, test=True):
        self.username = username
        self.password = password
        self.test = test

    def stamp(self, xml):
        raise NotImplementedError

    def cancel(self, csd, uuid, rfc_emisor, motivo, folio_sustitucion=None):
        raise NotImplementedError

    def status(self, uuid, rfc_emisor, rfc_receptor, total):
        raise NotImplementedError


@register('demo')
class DemoPAC(PAC):
    """Simulated PAC: validates the minimum and adds a fictitious
    TimbreFiscalDigital. It has NO fiscal validity.
    """
    rfc_prov_certif = 'SPR190613I52'
    no_certificado_sat = '00001000000000000000'

    def stamp(self, xml):
        root = etree.fromstring(xml)
        if not root.get('Sello'):
            raise PACRejected(gettext(
                    'account_invoice_mx_cfdi.msg_pac_not_sealed'))
        if root.get('Version') != '4.0':
            raise PACRejected(gettext(
                    'account_invoice_mx_cfdi.msg_pac_version'))
        complemento = root.find('{%s}Complemento' % cfdi.CFDI_NS)
        if complemento is None:
            complemento = etree.SubElement(
                root, '{%s}Complemento' % cfdi.CFDI_NS)
        elif complemento.find(
                '{%s}TimbreFiscalDigital' % cfdi.TFD_NS) is not None:
            raise PACRejected(gettext(
                    'account_invoice_mx_cfdi.msg_pac_stamped'))
        tfd = etree.SubElement(
            complemento, '{%s}TimbreFiscalDigital' % cfdi.TFD_NS,
            nsmap={'tfd': cfdi.TFD_NS, 'xsi': cfdi.XSI_NS})
        tfd.set('{%s}schemaLocation' % cfdi.XSI_NS, cfdi.TFD_SCHEMA_LOCATION)
        now = dt.datetime.now(ZoneInfo('America/Mexico_City'))
        tfd.set('Version', '1.1')
        # The same seal always gives the same fiscal folio
        tfd.set('UUID', str(uuidlib.uuid5(
                    uuidlib.NAMESPACE_URL, root.get('Sello'))).upper())
        tfd.set('FechaTimbrado', now.strftime('%Y-%m-%dT%H:%M:%S'))
        tfd.set('RfcProvCertif', self.rfc_prov_certif)
        tfd.set('Leyenda', 'DEMO SIN VALIDEZ FISCAL')
        tfd.set('SelloCFD', root.get('Sello'))
        tfd.set('NoCertificadoSAT', self.no_certificado_sat)
        digest = hashlib.sha256(
            cfdi.tfd_cadena_original(tfd).encode('utf-8')).digest()
        tfd.set('SelloSAT', base64.b64encode(digest * 8).decode('ascii'))
        return cfdi.to_bytes(root)

    def cancel(self, csd, uuid, rfc_emisor, motivo, folio_sustitucion=None):
        if motivo == '01' and not folio_sustitucion:
            raise PACRejected(gettext(
                    'account_invoice_mx_cfdi.msg_pac_replacement'))
        return 'cancelled'

    def status(self, uuid, rfc_emisor, rfc_receptor, total):
        return 'unknown'


@register('finkok')
class FinkokPAC(PAC):
    """SOAP service of Finkok.

    Contract: https://demo-facturacion.finkok.com/servicios/soap/stamp.wsdl
    and https://demo-facturacion.finkok.com/servicios/soap/cancel.wsdl
    """
    SOAP = 'http://schemas.xmlsoap.org/soap/envelope/'
    NS = 'http://facturacion.finkok.com/%s'
    TYPES = 'apps.services.soap.core.views'
    HOSTS = {
        True: 'https://demo-facturacion.finkok.com',
        False: 'https://facturacion.finkok.com',
        }

    def _call(self, service, method, *params):
        "Call `method` and return the element with its result"
        ns = self.NS % service
        envelope = etree.Element(
            '{%s}Envelope' % self.SOAP, nsmap={'soap': self.SOAP})
        body = etree.SubElement(envelope, '{%s}Body' % self.SOAP)
        request = etree.SubElement(
            body, '{%s}%s' % (ns, method), nsmap={None: ns})
        for name, value in params:
            node = etree.SubElement(request, '{%s}%s' % (ns, name))
            if isinstance(value, dict):
                etree.SubElement(
                    node, '{%s}UUID' % self.TYPES, attrib=value,
                    nsmap={'t': self.TYPES})
            elif isinstance(value, bytes):
                node.text = base64.b64encode(value).decode('ascii')
            else:
                node.text = value or ''
        http_request = urllib.request.Request(
            '%s/servicios/soap/%s' % (self.HOSTS[bool(self.test)], service),
            data=cfdi.to_bytes(envelope), headers={
                'Content-Type': 'text/xml; charset=utf-8',
                'SOAPAction': '"%s"' % method,
                })
        try:
            try:
                with urllib.request.urlopen(
                        http_request, timeout=TIMEOUT) as response:
                    content = response.read()
            except urllib.error.HTTPError as error:
                # The SOAP errors come with the HTTP code 500
                content = error.read()
            root = etree.fromstring(
                content, etree.XMLParser(
                    resolve_entities=False, huge_tree=True))
        except (OSError, http.client.HTTPException) as error:
            raise PACError(gettext(
                    'account_invoice_mx_cfdi.msg_pac_no_answer',
                    error=error)) from error
        except etree.XMLSyntaxError as error:
            raise PACError(gettext(
                    'account_invoice_mx_cfdi.msg_pac_bad_answer')) from error
        fault = root.find('.//{%s}Fault' % self.SOAP)
        if fault is not None:
            raise PACError("Finkok: %s" % fault.findtext('faultstring'))
        result = root.find('.//{*}%sResult' % method)
        if result is None:
            raise PACError(gettext(
                    'account_invoice_mx_cfdi.msg_pac_bad_answer'))
        return result

    @property
    def _credentials(self):
        return [('username', self.username), ('password', self.password)]

    @staticmethod
    def _stamped_xml(result):
        xml = result.findtext('{*}xml')
        if xml and result.findtext('{*}UUID'):
            return xml.encode('utf-8')

    def stamp(self, xml):
        result = self._call('stamp', 'stamp', ('xml', xml),
            *self._credentials)
        stamped = self._stamped_xml(result)
        if stamped:
            return stamped
        errors = [(
                (i.findtext('{*}CodigoError') or '').strip(),
                i.findtext('{*}MensajeIncidencia') or '',
                i.findtext('{*}ExtraInfo') or '')
            for i in result.iterfind('.//{*}Incidencia')]
        if any(code == '307' for code, _, _ in errors):
            # Already stamped, e.g. if the response was lost
            stamped = self._stamped_xml(self._call(
                    'stamp', 'stamped', ('xml', xml), *self._credentials))
            if stamped:
                return stamped
        if not errors:
            raise PACError("Finkok: %s" % (
                    result.findtext('{*}faultstring')
                    or result.findtext('{*}CodEstatus')
                    or gettext(
                        'account_invoice_mx_cfdi.msg_pac_bad_answer')))
        raise PACRejected('\n'.join(
                ' '.join(filter(None, error)) for error in errors))

    def cancel(self, csd, uuid, rfc_emisor, motivo, folio_sustitucion=None):
        attributes = {'UUID': uuid, 'Motivo': motivo}
        if motivo == '01':
            if not folio_sustitucion:
                raise PACRejected(gettext(
                        'account_invoice_mx_cfdi.msg_pac_replacement'))
            attributes['FolioSustitucion'] = folio_sustitucion
        result = self._call('cancel', 'cancel',
            ('UUIDS', attributes),
            *self._credentials,
            ('taxpayer_id', rfc_emisor),
            ('cer', csd.certificate_pem),
            ('key', csd.key_pem(self.password)),
            ('store_pending', 'false'))
        folio = result.find('.//{*}Folio')
        code = ((folio.findtext('{*}EstatusUUID') if folio is not None
                else None) or '').strip()
        if code == '205' or 'no encontrado' in (
                result.findtext('{*}CodEstatus') or '').lower():
            raise PACError(gettext(
                    'account_invoice_mx_cfdi.msg_pac_not_registered'))
        if folio is None:
            raise PACError("Finkok: %s" % (
                    result.findtext('{*}CodEstatus')
                    or gettext(
                        'account_invoice_mx_cfdi.msg_pac_bad_answer')))
        detail = folio.findtext('{*}EstatusCancelacion') or ''
        # 201: request received, 202: already requested
        if code not in {'201', '202'}:
            raise PACRejected(' '.join(filter(None, [code, detail])))
        if detail.lower().startswith('cancelado'):
            return 'cancelled'
        return 'pending'

    def status(self, uuid, rfc_emisor, rfc_receptor, total):
        result = self._call('cancel', 'get_sat_status',
            *self._credentials,
            ('taxpayer_id', rfc_emisor),
            ('rtaxpayer_id', rfc_receptor),
            ('uuid', uuid),
            ('total', str(total)))
        state = (result.findtext('.//{*}Estado') or '').strip().lower()
        detail = (
            result.findtext('.//{*}EstatusCancelacion') or '').strip().lower()
        if state == 'cancelado':
            return 'cancelled'
        if state == 'vigente':
            if 'rechazada' in detail:
                return 'rejected'
            if 'proceso' in detail:
                return 'pending'
            cancelable = result.findtext('.//{*}EsCancelable') or ''
            if cancelable.strip().lower() == 'no cancelable':
                return 'not_cancelable'
            return 'stamped'
        return 'unknown'
