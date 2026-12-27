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
        "CFDI Invoicing",
        help="Stamp customer invoices automatically when they are posted.")
    _mx_states = {
        'required': Bool(Eval('mx_cfdi_enabled')),
        }
    mx_regimen_fiscal = fields.Many2One(
        'mx.sat.code', "Tax Regime", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_RegimenFiscal')], states=_mx_states)
    mx_lugar_expedicion = fields.Many2One(
        'mx.sat.codigo_postal', "Place of Issue", ondelete='RESTRICT',
        states=_mx_states,
        help="The postal code of the address of issue.")
    mx_global_periodicidad = fields.Many2One(
        'mx.sat.code', "Global Invoice Periodicity", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Periodicidad')],
        help="Group the sales to the general public in a global invoice of "
        "this period.\nLeave empty to stamp a CFDI for each sale.")
    mx_csd_certificate = fields.Binary(
        "CSD Certificate (.cer)", states=_mx_states)
    # The secrets are write only: they are stored encrypted and never sent back
    # to the client.
    mx_csd_key = fields.Function(fields.Binary(
            "CSD Private Key (.key)",
            help="For security it is not displayed once saved."),
        'get_mx_secret', setter='set_mx_secret')
    mx_csd_key_encrypted = fields.Binary("Encrypted CSD Key", readonly=True)
    mx_csd_password = fields.Function(fields.Char(
            "CSD Password", strip=False,
            help="For security it is not displayed once saved."),
        'get_mx_secret', setter='set_mx_secret')
    mx_csd_password_encrypted = fields.Binary(
        "Encrypted CSD Password", readonly=True)
    mx_csd_key_saved = fields.Function(
        fields.Boolean("Key and Password Stored"),
        'get_mx_csd_key_saved')
    mx_cadena_xslt = fields.Char(
        "Original String XSLT",
        help="Optional local path to the cadenaoriginal_4_0.xslt of the SAT. "
        "Leave empty to use the internal implementation.")
    mx_pac = fields.Selection(PAC, "PAC", states=_mx_states)
    mx_pac_username = fields.Char("PAC User")
    mx_pac_password = fields.Function(fields.Char(
            "PAC Password", strip=False,
            help="For security it is not displayed once saved."),
        'get_mx_secret', setter='set_mx_secret')
    mx_pac_password_encrypted = fields.Binary(
        "Encrypted PAC Password", readonly=True)
    mx_pac_test = fields.Boolean("PAC in Test Mode")
    mx_csd_no_certificado = fields.Function(
        fields.Char("Certificate Number"), 'get_mx_csd_info')
    mx_csd_rfc = fields.Function(
        fields.Char("RFC of the Certificate"), 'get_mx_csd_info')
    mx_csd_valid_until = fields.Function(
        fields.DateTime("Certificate Expiration"), 'get_mx_csd_info')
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
        # The first versions stored the secrets without encryption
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
        # The access is checked on `name`; the encrypted column is internal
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
        "Decrypted secret; only for use on the server"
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
        "CSD ready to seal for the company"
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
