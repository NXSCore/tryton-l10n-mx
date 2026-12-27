# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.pool import PoolMeta


class LineDiscount(metaclass=PoolMeta):
    __name__ = 'sale.line'

    def get_invoice_line(self):
        lines = super().get_invoice_line()
        for line in lines:
            if (line.unit_price is not None and self.base_price
                    and self.base_price > line.unit_price):
                line.mx_precio_lista = self.base_price
        return lines
