# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta


class Party(metaclass=PoolMeta):
    __name__ = 'party.party'
    mx_regimen_fiscal = fields.Many2One(
        'mx.sat.code', "Régimen Fiscal (SAT)", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_RegimenFiscal')],
        help="Régimen fiscal tal como aparece en la Constancia de "
        "Situación Fiscal.")
    mx_uso_cfdi = fields.Many2One(
        'mx.sat.code', "Uso CFDI", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_UsoCFDI')],
        help="Uso CFDI por defecto para las facturas de este tercero.")

    @property
    def mx_rfc(self):
        for identifier in self.identifiers:
            # Tryton >= 7.x renombra mx_rfc a mx_vat
            if identifier.type in {'mx_vat', 'mx_rfc'}:
                return identifier.code.upper().replace('-', '').replace(
                    ' ', '')

    @property
    def mx_persona(self):
        "'fisica' (RFC de 13) o 'moral' (RFC de 12)"
        rfc = self.mx_rfc
        if rfc:
            return 'fisica' if len(rfc) == 13 else 'moral'
