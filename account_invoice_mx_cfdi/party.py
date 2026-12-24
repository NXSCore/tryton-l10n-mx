# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import PoolMeta


class Party(metaclass=PoolMeta):
    __name__ = 'party.party'
    mx_regimen_fiscal = fields.Many2One(
        'mx.sat.code', "Tax Regime (SAT)", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_RegimenFiscal')],
        help='The tax regime as it appears on the "Constancia de Situación '
        'Fiscal".')
    mx_uso_cfdi = fields.Many2One(
        'mx.sat.code', "CFDI Use", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_UsoCFDI')],
        help="The default CFDI use for the invoices of this party.")

    mx_tipo_receptor = fields.Selection([
            (None, "National with RFC"),
            ('publico', "General Public"),
            ('extranjero', "Foreign without RFC"),
            ], "CFDI Recipient Type", sort=False,
        help='With "General Public" or "Foreign" the invoice uses the generic '
        "RFC of the SAT.")

    @property
    def mx_receptor(self):
        "Return 'publico', 'extranjero' or None for a recipient with RFC"
        return {
            'XAXX010101000': 'publico',
            'XEXX010101000': 'extranjero',
            }.get(self.mx_rfc, self.mx_tipo_receptor)

    @property
    def mx_rfc(self):
        for identifier in self.identifiers:
            # Tryton >= 7.x renames mx_rfc to mx_vat
            if identifier.type in {'mx_vat', 'mx_rfc'}:
                return identifier.code.upper().replace('-', '').replace(
                    ' ', '')

    @property
    def mx_persona(self):
        "Return 'fisica' (RFC of 13) or 'moral' (RFC of 12)"
        rfc = self.mx_rfc
        if rfc:
            return 'fisica' if len(rfc) == 13 else 'moral'
