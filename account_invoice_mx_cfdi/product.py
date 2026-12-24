# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'
    mx_clave_prod_serv = fields.Many2One(
        'mx.sat.prodserv', "Clave Producto/Servicio SAT",
        ondelete='RESTRICT',
        help="Clave del catálogo c_ClaveProdServ. Busque por clave, "
        "descripción o palabras similares.")


class Uom(metaclass=PoolMeta):
    __name__ = 'product.uom'
    mx_clave_unidad = fields.Many2One(
        'mx.sat.unidad', "Clave Unidad SAT", ondelete='RESTRICT',
        help="Clave del catálogo c_ClaveUnidad (p. ej. H87 pieza, "
        "E48 servicio, KGM kilogramo).")
