# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from sql import Null

from trytond.i18n import gettext
from trytond.model import fields
from trytond.pool import PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction

from . import cfdi, crypto
from .catalogs import PAC
from .exceptions import CFDIError

SECRETS = ['mx_csd_key', 'mx_csd_password', 'mx_pac_password']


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
    # Los secretos solo se pueden escribir: se guardan cifrados y nunca se
    # devuelven al cliente.
    mx_csd_key = fields.Function(fields.Binary(
            "Llave privada CSD (.key)",
            help="Por seguridad no se muestra después de guardarla."),
        'get_mx_secret', setter='set_mx_secret')
    mx_csd_key_encrypted = fields.Binary("Llave CSD cifrada", readonly=True)
    mx_csd_password = fields.Function(fields.Char(
            "Contraseña CSD", strip=False,
            help="Por seguridad no se muestra después de guardarla."),
        'get_mx_secret', setter='set_mx_secret')
    mx_csd_password_encrypted = fields.Binary(
        "Contraseña CSD cifrada", readonly=True)
    mx_csd_key_saved = fields.Function(
        fields.Boolean("Llave y contraseña guardadas"),
        'get_mx_csd_key_saved')
    mx_cadena_xslt = fields.Char(
        "XSLT cadena original",
        help="Ruta local opcional al cadenaoriginal_4_0.xslt del SAT. Si "
        "se deja vacío se usa la implementación interna.")
    mx_pac = fields.Selection(PAC, "PAC", states=_mx_states)
    mx_pac_username = fields.Char("Usuario PAC")
    mx_pac_password = fields.Function(fields.Char(
            "Contraseña PAC", strip=False,
            help="Por seguridad no se muestra después de guardarla."),
        'get_mx_secret', setter='set_mx_secret')
    mx_pac_password_encrypted = fields.Binary(
        "Contraseña PAC cifrada", readonly=True)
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

    @classmethod
    def __register__(cls, module):
        cursor = Transaction().connection.cursor()
        table = cls.__table__()
        table_h = cls.__table_handler__(module)
        # Las primeras versiones guardaban los secretos sin cifrar
        plain = {}
        for name in SECRETS:
            if table_h.column_exist(name):
                cursor.execute(*table.select(
                        table.id, getattr(table, name),
                        where=getattr(table, name) != Null))
                plain[name] = [(i, v) for i, v in cursor if v]

        super().__register__(module)

        table_h = cls.__table_handler__(module)
        for name, rows in plain.items():
            for id_, value in rows:
                cursor.execute(*table.update(
                        [getattr(table, name + '_encrypted')],
                        [fields.Binary.cast(crypto.encrypt(value))],
                        where=table.id == id_))
            table_h.drop_column(name)

    def get_mx_secret(self, name):
        return None

    @classmethod
    def set_mx_secret(cls, companies, name, value):
        # El permiso se revisa sobre `name`; la columna cifrada es interna
        with Transaction().set_context(_check_access=False):
            cls.write(cls.browse(companies), {
                    name + '_encrypted': crypto.encrypt(value),
                    })

    def get_mx_csd_key_saved(self, name):
        cls = self.__class__
        with Transaction().set_context(_check_access=False):
            company = cls(self.id)
            return bool(
                company.mx_csd_key_encrypted
                and company.mx_csd_password_encrypted)

    def _mx_secret(self, name):
        "Secreto descifrado; solo para uso del servidor"
        cls = self.__class__
        with Transaction().set_context(_check_access=False):
            return crypto.decrypt(
                getattr(cls(self.id), name + '_encrypted'))

    def get_mx_csd_info(self, name):
        if not self.mx_csd_certificate:
            return None
        try:
            csd = cfdi.CSD.from_certificate(bytes(self.mx_csd_certificate))
        except ValueError:
            return None
        if name == 'mx_csd_valid_until':
            return csd.certificate.not_valid_after_utc.replace(tzinfo=None)
        elif name == 'mx_csd_rfc':
            return csd.rfc
        return csd.no_certificado

    def mx_get_csd(self):
        "CSD listo para sellar por la empresa"
        key = self._mx_secret('mx_csd_key')
        password = self._mx_secret('mx_csd_password')
        if not (self.mx_csd_certificate and key and password):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_missing',
                    company=self.rec_name))
        try:
            csd = cfdi.CSD(bytes(self.mx_csd_certificate), key, password)
        except (ValueError, TypeError) as error:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_password',
                    company=self.rec_name)) from error
        try:
            csd.check(self.party.mx_rfc)
        except cfdi.CSDError as error:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_csd_invalid',
                    company=self.rec_name, error=str(error))) from error
        return csd

    def mx_get_pac(self):
        from .pac import get_pac
        password = self._mx_secret('mx_pac_password')
        with Transaction().set_context(_check_access=False):
            username = self.__class__(self.id).mx_pac_username
        return get_pac(
            self.mx_pac or 'demo', username=username,
            password=password.decode('utf-8') if password else None,
            test=self.mx_pac_test)
