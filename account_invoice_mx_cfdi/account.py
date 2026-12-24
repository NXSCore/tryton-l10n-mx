# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta

from .catalogs import TIPO_FACTOR


class Tax(metaclass=PoolMeta):
    __name__ = 'account.tax'
    mx_impuesto = fields.Many2One(
        'mx.sat.code', "Impuesto SAT", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Impuesto')],
        help="Clave c_Impuesto. Un impuesto con tasa negativa se reporta "
        "como retención.")
    mx_tipo_factor = fields.Selection(TIPO_FACTOR, "Tipo Factor SAT")

    @classmethod
    def default_mx_tipo_factor(cls):
        return 'Tasa'
