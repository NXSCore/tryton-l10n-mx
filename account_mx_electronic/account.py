# This file is part of account_mx_electronic.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import ModelSQL, ModelView, Unique, fields
from trytond.pool import PoolMeta
from trytond.pyson import Eval

# Rubros cuya naturaleza es contraria a la de su grupo
ACREEDORAS = {
    '108', '116', '171', '172', '183', '189', '503', '702', '704'}
DEUDORAS = {'304.02', '305.02', '402'}


def naturaleza(code):
    "Naturaleza habitual de un código agrupador: D deudora, A acreedora"
    if code[0] == '8':  # Cuentas de orden: la .02 es la contracuenta
        return 'A' if code[3:] == '.02' else 'D'
    for key in (code, code[:3]):
        if key in ACREEDORAS:
            return 'A'
        if key in DEUDORAS:
            return 'D'
    return 'A' if code[0] in '234' else 'D'


class CodigoAgrupador(ModelSQL, ModelView):
    __name__ = 'mx.sat.codigo_agrupador'
    __string__ = "Código agrupador SAT"
    code = fields.Char("Código", required=True)
    name = fields.Char("Nombre", required=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints.append(
            ('code_unique', Unique(t, t.code),
                'account_mx_electronic.msg_codigo_unique'))
        cls._order.insert(0, ('code', 'ASC'))

    def get_rec_name(self, name):
        return '%s - %s' % (self.code, self.name)

    @classmethod
    def search_rec_name(cls, name, clause):
        operator, value = clause[1:3]
        code_value = value
        if operator.endswith('like') and isinstance(value, str):
            code_value = value.lstrip('%')
        bool_op = (
            'AND' if operator.startswith('!') or operator.startswith('not ')
            else 'OR')
        return [bool_op,
            ('code', operator, code_value),
            ('name', operator, value),
            ]


class AccountTemplate(metaclass=PoolMeta):
    __name__ = 'account.account.template'
    mx_codigo_agrupador = fields.Many2One(
        'mx.sat.codigo_agrupador', "Código agrupador SAT",
        ondelete='RESTRICT')
    mx_naturaleza = fields.Selection('get_naturalezas', "Naturaleza")

    @classmethod
    def get_naturalezas(cls):
        return Account.mx_naturaleza.selection

    def _get_account_value(self, account=None):
        values = super()._get_account_value(account=account)
        for name in ['mx_codigo_agrupador', 'mx_naturaleza']:
            value = getattr(self, name)
            if not account or getattr(account, name) != value:
                values[name] = value.id if hasattr(value, 'id') else value
        return values


class Account(metaclass=PoolMeta):
    __name__ = 'account.account'
    mx_codigo_agrupador = fields.Many2One(
        'mx.sat.codigo_agrupador', "Código agrupador SAT",
        ondelete='RESTRICT',
        help="Las cuentas sin código no se incluyen en la contabilidad "
        "electrónica.")
    mx_naturaleza = fields.Selection([
            (None, ""),
            ('D', "Deudora"),
            ('A', "Acreedora"),
            ], "Naturaleza", sort=False,
        states={'invisible': ~Eval('mx_codigo_agrupador')},
        help="Si se deja vacía se usa la habitual de su código agrupador.")

    @property
    def mx_naturaleza_used(self):
        return self.mx_naturaleza or naturaleza(
            self.mx_codigo_agrupador.code)
