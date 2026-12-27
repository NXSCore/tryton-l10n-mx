# This file is part of account_mx_electronic.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Bank data of the payments, for the journal entries sent to the SAT."""
import re

from trytond.i18n import gettext
from trytond.model import fields
from trytond.model.exceptions import ValidationError
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval
from trytond.transaction import Transaction

from . import contabilidad

CHEQUE, TRANSFERENCIA = '02', '03'


def clabe_banco(number):
    "Return the code of the bank of a CLABE, None if it is not valid"
    number = re.sub(r'[\s-]', '', number or '')
    if not re.fullmatch(r'[0-9]{18}', number):
        return None
    control = sum(
        int(digit) * weight % 10
        for digit, weight in zip(number[:17], (3, 7, 1) * 6))
    return number[:3] if (10 - control % 10) % 10 == int(number[17]) else None


class Bank(metaclass=PoolMeta):
    __name__ = 'bank'
    mx_codigo = fields.Char(
        "SAT Bank Code", size=3,
        help="The 3 digits of the catalog of banks of the SAT. It is not "
        "needed for the accounts with a CLABE. Use 999 for foreign banks.")

    @classmethod
    def validate_fields(cls, banks, field_names):
        super().validate_fields(banks, field_names)
        if field_names and 'mx_codigo' not in field_names:
            return
        for bank in banks:
            if bank.mx_codigo and not re.fullmatch(
                    r'[0-9]{3}', bank.mx_codigo):
                raise ValidationError(gettext(
                        'account_mx_electronic.msg_bank_code_invalid',
                        code=bank.mx_codigo, bank=bank.rec_name))


class BankAccount(metaclass=PoolMeta):
    __name__ = 'bank.account'

    @property
    def mx_cuenta(self):
        "Data for the electronic accounting"
        numbers = [n.number for n in self.numbers if n.active]
        numero = numbers[0] if numbers else None
        codigo = self.bank.mx_codigo if self.bank else None
        extranjero = None
        for number in numbers:
            banco = clabe_banco(number)
            if banco:
                numero, codigo = re.sub(r'[\s-]', '', number), banco
                break
        else:
            if codigo == contabilidad.OTRO_BANCO:
                extranjero = self.bank.party.name
        return contabilidad.CuentaBancaria(
            numero=numero, banco=codigo, banco_extranjero=extranjero)


class _CompanyParty:
    __slots__ = ()
    mx_company_party = fields.Function(
        fields.Many2One(
            'party.party', "Company Party",
            context={
                'company': Eval('company', -1),
                },
            depends=['company']),
        'on_change_with_mx_company_party')

    @fields.depends('company')
    def on_change_with_mx_company_party(self, name=None):
        return self.company.party if self.company else None


class PaymentMethod(_CompanyParty, metaclass=PoolMeta):
    __name__ = 'account.invoice.payment.method'
    mx_cuenta_bancaria = fields.Many2One(
        'bank.account', "Company Bank Account", ondelete='RESTRICT',
        domain=[
            ('owners', '=', Eval('mx_company_party', -1)),
            ],
        help="It is reported on the journal entries of the electronic "
        "accounting.")


class Move(_CompanyParty, metaclass=PoolMeta):
    __name__ = 'account.move'
    mx_forma_pago = fields.Many2One(
        'mx.sat.code', "SAT Payment Form", ondelete='RESTRICT',
        domain=[
            ('catalog', '=', 'c_FormaPago'),
            ('code', '!=', '99'),
            ])
    mx_forma_pago_codigo = fields.Function(
        fields.Char("Payment Form Code"),
        'on_change_with_mx_forma_pago_codigo')
    mx_cuenta_empresa = fields.Many2One(
        'bank.account', "Company Bank Account", ondelete='RESTRICT',
        domain=[
            ('owners', '=', Eval('mx_company_party', -1)),
            ])
    mx_cuenta_tercero = fields.Many2One(
        'bank.account', "Other Bank Account", ondelete='RESTRICT',
        help="The account of the customer or supplier, or the destination "
        "account of a transfer between accounts of the company.")
    mx_num_cheque = fields.Char(
        "Check Number", size=20,
        states={
            'invisible': Eval('mx_forma_pago_codigo') != CHEQUE,
            })

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # They can be completed after posting
        cls._check_modify_exclude |= {
            'mx_forma_pago', 'mx_cuenta_empresa', 'mx_cuenta_tercero',
            'mx_num_cheque'}

    @fields.depends('mx_forma_pago')
    def on_change_with_mx_forma_pago_codigo(self, name=None):
        return self.mx_forma_pago.code if self.mx_forma_pago else None

    @classmethod
    def copy(cls, moves, default=None):
        default = default.copy() if default is not None else {}
        for name in [
                'mx_forma_pago', 'mx_cuenta_empresa', 'mx_cuenta_tercero',
                'mx_num_cheque']:
            default.setdefault(name, None)
        return super().copy(moves, default=default)


def _cuenta_unica(party):
    "The bank account of the party, if there is no doubt"
    accounts = party.bank_accounts_used if party else []
    return accounts[0] if len(accounts) == 1 else None


class Invoice(metaclass=PoolMeta):
    __name__ = 'account.invoice'

    def pay_invoice(self, amount, payment_method, *args, **kwargs):
        pool = Pool()
        Move = pool.get('account.move')
        lines = super().pay_invoice(amount, payment_method, *args, **kwargs)
        if lines:
            context = Transaction().context
            forma_pago = payment_method.mx_forma_pago
            if 'mx_cuenta_tercero' in context:
                cuenta = context['mx_cuenta_tercero']
            elif forma_pago and forma_pago.code in {CHEQUE, TRANSFERENCIA}:
                cuenta = _cuenta_unica(kwargs.get('party') or self.party)
            else:
                cuenta = None
            Move.write([lines[0].move], {
                    'mx_forma_pago': forma_pago,
                    'mx_cuenta_empresa': payment_method.mx_cuenta_bancaria,
                    'mx_cuenta_tercero': cuenta,
                    'mx_num_cheque': context.get('mx_num_cheque'),
                    })
        return lines


class PayInvoiceStart(metaclass=PoolMeta):
    __name__ = 'account.invoice.pay.start'
    mx_forma_pago_codigo = fields.Char("Payment Form Code", readonly=True)
    mx_cuenta_tercero = fields.Many2One(
        'bank.account', "Bank Account of the Payee",
        domain=[
            ('owners', '=', Eval('payee', -1)),
            ],
        states={
            'invisible': ~Eval('mx_forma_pago_codigo').in_(
                [CHEQUE, TRANSFERENCIA]),
            },
        help="It is reported on the journal entries of the electronic "
        "accounting.")
    mx_num_cheque = fields.Char(
        "Check Number", size=20,
        states={
            'invisible': Eval('mx_forma_pago_codigo') != CHEQUE,
            })

    @fields.depends('payment_method')
    def on_change_with_mx_forma_pago_codigo(self):
        method = self.payment_method
        return (
            method.mx_forma_pago.code if method and method.mx_forma_pago
            else None)

    @fields.depends('payee')
    def on_change_with_mx_cuenta_tercero(self):
        return _cuenta_unica(self.payee)


class PayInvoice(metaclass=PoolMeta):
    __name__ = 'account.invoice.pay'

    def default_start(self, fields):
        pool = Pool()
        Party = pool.get('party.party')
        default = super().default_start(fields)
        if default.get('payee'):
            cuenta = _cuenta_unica(Party(default['payee']))
            default['mx_cuenta_tercero'] = cuenta.id if cuenta else None
        return default

    def transition_pay(self):
        codigo = self.start.on_change_with_mx_forma_pago_codigo()
        cuenta = self.start.mx_cuenta_tercero
        with Transaction().set_context(
                mx_cuenta_tercero=(
                    cuenta.id if cuenta
                    and codigo in {CHEQUE, TRANSFERENCIA} else None),
                mx_num_cheque=(
                    self.start.mx_num_cheque if codigo == CHEQUE else None)):
            return super().transition_pay()
