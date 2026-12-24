# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'
    mx_clave_prod_serv = fields.Many2One(
        'mx.sat.prodserv', "SAT Product/Service Code",
        ondelete='RESTRICT',
        help="Code of the c_ClaveProdServ catalog. "
        "Search by code, description or similar words.")


class Uom(metaclass=PoolMeta):
    __name__ = 'product.uom'
    mx_clave_unidad = fields.Many2One(
        'mx.sat.unidad', "SAT Unit Code", ondelete='RESTRICT',
        help="Code of the c_ClaveUnidad catalog (e.g. H87 piece, E48 service, "
        "KGM kilogram).")
