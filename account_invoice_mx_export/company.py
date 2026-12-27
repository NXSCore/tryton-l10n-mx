# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta


class Company(metaclass=PoolMeta):
    __name__ = 'company.company'
    mx_curp = fields.Char(
        "CURP", size=18,
        help="Required on the export invoices of a natural person.")
