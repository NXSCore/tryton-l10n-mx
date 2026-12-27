# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from decimal import Decimal

from trytond.model import fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval

from .catalogs import CLAVE_UNIDAD


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'
    _mx_states = {
        'invisible': Eval('type') == 'service',
        }
    mx_fraccion = fields.Many2One(
        'mx.sat.fraccion', "Tariff Code", ondelete='RESTRICT',
        states=_mx_states,
        help="The tariff code with its NICO (10 digits) to export the "
        "product.")
    mx_factor_aduana = fields.Numeric(
        "Customs Quantity", digits=(None, 6), states=_mx_states,
        domain=['OR',
            ('mx_factor_aduana', '=', None),
            ('mx_factor_aduana', '>', 0),
            ],
        help="How many customs units are in one default unit of the product, "
        "e.g. its net weight in kilograms.\n"
        "Leave empty if the unit can be converted.")
    del _mx_states

    def mx_cantidad_aduana(self, quantity, unit):
        "Quantity in the unit of the tariff code, None if it is not known"
        pool = Pool()
        Uom = pool.get('product.uom')
        if self.mx_factor_aduana:
            quantity = Uom.compute_qty(
                unit, quantity, self.default_uom, round=False)
            return Decimal(str(quantity)) * self.mx_factor_aduana
        codes = CLAVE_UNIDAD.get(self.mx_fraccion.unidad, set())
        if unit.mx_clave_unidad and unit.mx_clave_unidad.code in codes:
            return Decimal(str(quantity))
        uoms = Uom.search([
                ('category', '=', unit.category.id),
                ('mx_clave_unidad.code', 'in', list(codes)),
                ], limit=1)
        if uoms:
            return Decimal(str(Uom.compute_qty(
                        unit, quantity, uoms[0], round=False)))
