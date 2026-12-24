# This file is part of account_mx_electronic.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import re

from trytond.i18n import gettext
from trytond.model import fields
from trytond.model.exceptions import ValidationError
from trytond.pool import PoolMeta
from trytond.pyson import Eval

UUID = re.compile(r'^[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}$')


class Invoice(metaclass=PoolMeta):
    __name__ = 'account.invoice'
    mx_uuid_recibido = fields.Char(
        "Supplier Fiscal Folio",
        states={
            'invisible': Eval('type') != 'in',
            },
        help="The UUID of the received CFDI. It is reported on the journal "
            "entries.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # It can be filled in after posting
        cls._check_modify_exclude.add('mx_uuid_recibido')

    @fields.depends('mx_uuid_recibido')
    def on_change_mx_uuid_recibido(self):
        if self.mx_uuid_recibido:
            self.mx_uuid_recibido = self.mx_uuid_recibido.strip().upper()

    @classmethod
    def validate_fields(cls, invoices, field_names):
        super().validate_fields(invoices, field_names)
        if field_names and 'mx_uuid_recibido' not in field_names:
            return
        for invoice in invoices:
            uuid = invoice.mx_uuid_recibido
            if uuid and not UUID.match(uuid.upper()):
                raise ValidationError(gettext(
                        'account_mx_electronic.msg_uuid_invalid',
                        uuid=uuid, invoice=invoice.rec_name))

    @classmethod
    def copy(cls, invoices, default=None):
        default = default.copy() if default is not None else {}
        default.setdefault('mx_uuid_recibido', None)
        return super().copy(invoices, default=default)
