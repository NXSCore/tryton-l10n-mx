# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta
from trytond.pyson import Bool, Eval

from . import cfdi
from .catalogs import PAC


class Company(metaclass=PoolMeta):
    __name__ = 'company.company'
    mx_cfdi_enabled = fields.Boolean(
        "Facturación CFDI",
        help="Timbrar automáticamente las facturas de cliente al "
        "contabilizarlas.")
    _mx_states = {
        'required': Bool(Eval('mx_cfdi_enabled')),
        }
    mx_regimen_fiscal = fields.Many2One(
        'mx.sat.code', "Régimen Fiscal", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_RegimenFiscal')], states=_mx_states)
    mx_lugar_expedicion = fields.Many2One(
        'mx.sat.codigo_postal', "Lugar de Expedición", ondelete='RESTRICT',
        states=_mx_states,
        help="Código postal del domicilio de expedición.")
    mx_csd_certificate = fields.Binary(
        "Certificado CSD (.cer)", states=_mx_states)
    mx_csd_key = fields.Binary("Llave privada CSD (.key)", states=_mx_states)
    mx_csd_password = fields.Char(
        "Contraseña CSD", strip=False, states=_mx_states)
    mx_cadena_xslt = fields.Char(
        "XSLT cadena original",
        help="Ruta local opcional al cadenaoriginal_4_0.xslt del SAT. Si "
        "se deja vacío se usa la implementación interna.")
    mx_pac = fields.Selection(PAC, "PAC", states=_mx_states)
    mx_pac_username = fields.Char("Usuario PAC")
    mx_pac_password = fields.Char("Contraseña PAC", strip=False)
    mx_pac_test = fields.Boolean("PAC en modo pruebas")
    mx_csd_no_certificado = fields.Function(
        fields.Char("No. Certificado"), 'get_mx_csd_info')
    mx_csd_rfc = fields.Function(
        fields.Char("RFC del certificado"), 'get_mx_csd_info')
    mx_csd_valid_until = fields.Function(
        fields.DateTime("Vigencia del certificado"), 'get_mx_csd_info')
    del _mx_states

    @classmethod
    def default_mx_pac(cls):
        return 'demo'

    @classmethod
    def default_mx_pac_test(cls):
        return True

    def get_mx_csd_info(self, name):
        if not self.mx_csd_certificate:
            return None
        from cryptography import x509
        try:
            cert = x509.load_der_x509_certificate(
                bytes(self.mx_csd_certificate))
        except ValueError:
            return None
        if name == 'mx_csd_valid_until':
            return cert.not_valid_after_utc.replace(tzinfo=None)
        csd = cfdi.CSD.__new__(cfdi.CSD)
        csd.certificate = cert
        return {
            'mx_csd_no_certificado': lambda: csd.no_certificado,
            'mx_csd_rfc': lambda: csd.rfc,
            }[name]()

    def mx_get_csd(self):
        return cfdi.CSD(
            bytes(self.mx_csd_certificate), bytes(self.mx_csd_key),
            self.mx_csd_password)

    def mx_get_pac(self):
        from .pac import get_pac
        return get_pac(
            self.mx_pac or 'demo', username=self.mx_pac_username,
            password=self.mx_pac_password, test=self.mx_pac_test)
