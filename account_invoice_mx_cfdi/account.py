# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval

from .catalogs import TIPO_FACTOR


class TaxTemplate(metaclass=PoolMeta):
    __name__ = 'account.tax.template'
    # The SAT catalogs are not data of the module, so the template stores the
    # code and not the record
    mx_impuesto = fields.Selection([
            (None, ""),
            ('001', "Income Tax (ISR)"),
            ('002', "VAT (IVA)"),
            ('003', "Excise (IEPS)"),
            ('local', "Local"),
            ], "SAT Tax", sort=False)
    mx_tipo_factor = fields.Selection(TIPO_FACTOR, "SAT Factor Type")

    @classmethod
    def default_mx_tipo_factor(cls):
        return 'Tasa'

    def _get_tax_value(self, tax=None):
        Code = Pool().get('mx.sat.code')
        values = super()._get_tax_value(tax=tax)
        if not tax or tax.mx_tipo_factor != self.mx_tipo_factor:
            values['mx_tipo_factor'] = self.mx_tipo_factor
        local = self.mx_impuesto == 'local'
        if not tax or tax.mx_local != local:
            values['mx_local'] = local
        if self.mx_impuesto and not local and not (
                tax and tax.mx_impuesto
                and tax.mx_impuesto.code == self.mx_impuesto):
            codes = Code.search([
                    ('catalog', '=', 'c_Impuesto'),
                    ('code', '=', self.mx_impuesto),
                    ], limit=1)
            if codes:
                values['mx_impuesto'] = codes[0].id
        return values


class Tax(metaclass=PoolMeta):
    __name__ = 'account.tax'
    mx_impuesto = fields.Many2One(
        'mx.sat.code', "SAT Tax", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Impuesto')],
        states={'invisible': Eval('mx_local', False)},
        help="The c_Impuesto code. A tax with a negative rate is reported as "
        "a withholding.")
    mx_tipo_factor = fields.Selection(
        TIPO_FACTOR, "SAT Factor Type",
        states={'invisible': Eval('mx_local', False)})
    mx_local = fields.Boolean(
        "Local Tax",
        help='State or municipal tax or duty. It goes in the "Impuestos '
        'Locales" complement of the CFDI, with the description of the tax.')

    @classmethod
    def default_mx_tipo_factor(cls):
        return 'Tasa'
