# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Payment receipt complement 2.0 (REP).

When a PPD invoice is paid, a draft is prepared for each payment move. It is
reviewed, completed with the payment form and stamped with a button.
"""
import datetime as dt
from collections import defaultdict
from decimal import Decimal

from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.modules.currency.exceptions import RateError
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool
from trytond.pyson import Eval
from trytond.transaction import Transaction

from . import cfdi
from .catalogs import CFDI_STATE, MOTIVO_CANCELACION
from .comprobante import ComprobanteMixin
from .exceptions import CFDIError

# States in which the voucher exists, or may exist, for the SAT
ACTIVE = ['to_stamp', 'stamped', 'cancel_pending']
# Those that use a payment: all but the cancelled ones
OPEN = [None, 'error', *ACTIVE]


class Pago(ComprobanteMixin, ModelSQL, ModelView):
    __name__ = 'mx.cfdi.pago'
    __string__ = "Payment Complement"

    _states = {
        'readonly': Eval('mx_cfdi_state').in_([*ACTIVE, 'cancelled']),
        }
    company = fields.Many2One(
        'company.company', "Company", required=True, readonly=True)
    party = fields.Many2One(
        'party.party', "Customer", required=True, readonly=True,
        context={'company': Eval('company', -1)}, depends={'company'})
    move = fields.Many2One(
        'account.move', "Payment Move", required=True, readonly=True)
    currency = fields.Many2One(
        'currency.currency', "Payment Currency", required=True,
        states=_states,
        help="The currency in which the payment was received. It can be "
        "different from that of the invoices.")
    tipo_cambio = fields.Function(fields.Numeric(
            "Exchange Rate", digits=(None, 6),
            help="Pesos per unit of the payment currency."),
        'get_tipo_cambio')
    date = fields.Date(
        "Payment Date", required=True, states=_states,
        help="The day the payment was received.")
    forma_pago = fields.Many2One(
        'mx.sat.code', "Payment Form", ondelete='RESTRICT', states=_states,
        domain=[
            ('catalog', '=', 'c_FormaPago'),
            ('code', '!=', '99'),
            ])
    num_operacion = fields.Char(
        "Operation Number", size=100, states=_states,
        help="Optional: SPEI tracking key, check number, etc.")
    documentos = fields.One2Many(
        'mx.cfdi.pago.documento', 'pago', "Paid Invoices", readonly=True)
    amount = fields.Function(Monetary(
            "Amount", currency='currency', digits='currency'), 'get_amount')
    del _states

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [('date', 'DESC'), ('id', 'DESC')]
        cls.mx_cfdi_state.selection = [
            (None, "Draft") if key is None else (key, name)
            for key, name in CFDI_STATE if key != 'to_global']
        # 01 requires a replacement voucher and 04 is for global invoices
        cls.mx_cancel_motivo.selection = [
            (key, name) for key, name in MOTIVO_CANCELACION
            if key in {None, '02', '03'}]
        cls._buttons.update({
                'mx_stamp': {
                    'invisible': Eval('mx_cfdi_state').in_(
                        ['stamped', 'cancel_pending', 'cancelled']),
                    'depends': ['mx_cfdi_state'],
                    },
                'mx_cancel': {
                    'invisible': Eval('mx_cfdi_state') != 'stamped',
                    'depends': ['mx_cfdi_state'],
                    },
                'mx_check_cancel': {
                    'invisible': Eval('mx_cfdi_state') != 'cancel_pending',
                    'depends': ['mx_cfdi_state'],
                    },
                })

    def get_rec_name(self, name):
        return "Pago P%s - %s" % (self.id, self.party.rec_name)

    @classmethod
    def search_rec_name(cls, name, clause):
        return ['OR',
            ('party.rec_name', *clause[1:]),
            ('mx_cfdi_uuid', *clause[1:]),
            ('documentos.invoice.rec_name', *clause[1:]),
            ]

    def get_amount(self, name):
        amounts = [d.monto for d in self.documentos]
        if None not in amounts:
            return sum(amounts, Decimal(0))

    def get_tipo_cambio(self, name):
        try:
            rate = self._mx_tipo_cambio()
        except RateError:
            return None
        return cfdi.money(rate, cfdi.SIX) if rate else None

    # -----------------------------------------------------------------
    # Drafts from the payments
    # -----------------------------------------------------------------
    @classmethod
    def create_from_lines(cls, payments):
        "Create the missing drafts for {invoice: payment lines}"
        pool = Pool()
        Documento = pool.get('mx.cfdi.pago.documento')
        SATCode = pool.get('mx.sat.code')
        # The user who registers the payment may not have access to this model
        with Transaction().set_context(_check_access=False):
            candidates = [
                (invoice, line) for invoice, lines in payments.items()
                for line in lines
                if invoice.mx_ppd and invoice.total_amount > 0
                and invoice.state != 'cancelled'
                and line.credit > line.debit]
            existing = {d.payment_line for d in Documento.search([
                        ('payment_line', 'in', [
                                line.id for _, line in candidates]),
                        ('pago.mx_cfdi_state', 'in', OPEN),
                        ])}
            groups = defaultdict(list)
            for invoice, line in candidates:
                if line not in existing:
                    currency = cls._payment_currency(invoice, line)
                    groups[
                        line.move, invoice.party, currency].append(Documento(
                            invoice=invoice, payment_line=line,
                            amount=Documento.compute_amount(invoice, line)))
            forma_pago = Transaction().context.get('mx_forma_pago')
            if forma_pago:
                forma_pago = SATCode(forma_pago)
            pagos = [cls(
                    company=move.company, party=party, move=move,
                    currency=currency, date=move.date, forma_pago=forma_pago,
                    documentos=documentos)
                for (move, party, currency), documentos in groups.items()]
            cls.save(pagos)
        return pagos

    @classmethod
    def _payment_currency(cls, invoice, line):
        "Proposed currency for the payment, it can be changed on the draft"
        pool = Pool()
        Currency = pool.get('currency.currency')
        currency = Transaction().context.get('mx_moneda_pago')
        if currency:
            return Currency(currency)
        # That of the line of the bank
        currencies = {
            x.second_currency or line.move.company.currency
            for x in line.move.lines
            if x.account != line.account and x.debit > x.credit}
        if len(currencies) == 1:
            currency, = currencies
            return currency
        return invoice.currency

    @classmethod
    def remove_lines(cls, lines):
        "The lines are no longer payments of their invoice"
        pool = Pool()
        Documento = pool.get('mx.cfdi.pago.documento')
        with Transaction().set_context(_check_access=False):
            documentos = Documento.search([
                    ('payment_line', 'in', [int(line) for line in lines]),
                    ('pago.mx_cfdi_state', 'in', OPEN),
                    ])
            for documento in documentos:
                if documento.pago.mx_cfdi_state in ACTIVE:
                    raise AccessError(gettext(
                            'account_invoice_mx_cfdi.msg_pago_remove_line',
                            pago=documento.pago.rec_name,
                            invoice=documento.invoice.rec_name))
            pagos = list({d.pago for d in documentos})
            Documento.delete(documentos)
            cls.delete([p for p in cls.browse(pagos) if not p.documentos])

    @classmethod
    def check_modification(cls, mode, pagos, values=None, external=False):
        super().check_modification(
            mode, pagos, values=values, external=external)
        if mode == 'delete':
            for pago in pagos:
                if pago.mx_cfdi_state in {*ACTIVE, 'cancelled'}:
                    raise AccessError(gettext(
                            'account_invoice_mx_cfdi.msg_pago_delete',
                            pago=pago.rec_name))

    @classmethod
    def copy(cls, pagos, default=None):
        if pagos:
            raise AccessError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_copy'))
        return super().copy(pagos, default=default)

    # -----------------------------------------------------------------
    # Comprobante
    # -----------------------------------------------------------------
    def _mx_tipo_cambio(self):
        "Pesos per unit of the currency of the payment, on its date"
        pool = Pool()
        Currency = pool.get('currency.currency')
        if self.currency.code == 'MXN':
            return None
        if self.company.currency.code == 'MXN':
            # The exchange rate used to post it: the lines of the bank and
            # those of the invoices have the same amount
            lines = [
                x for x in self.move.lines
                if x.second_currency == self.currency
                and x.amount_second_currency]
            for side in ('debit', 'credit'):
                side_lines = [x for x in lines if getattr(x, side)]
                if side_lines:
                    return (
                        sum(getattr(x, side) for x in side_lines)
                        / sum(abs(x.amount_second_currency)
                            for x in side_lines))
        with Transaction().set_context(date=self.date):
            mxn, = Currency.search([('code', '=', 'MXN')], limit=1)
            return Currency.compute(
                self.currency, Decimal(1), mxn, round=False)

    def mx_get_comprobante(self):
        company = self.company
        if not company.party.mx_rfc:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_emisor_rfc',
                    company=company.rec_name))
        if not self.documentos:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_empty',
                    pago=self.rec_name))
        if not self.forma_pago:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_forma',
                    pago=self.rec_name))
        now = self._mx_now()
        if self.date > now.date():
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_future',
                    pago=self.rec_name))
        # The time of the payment is unknown: the SAT asks to use 12:00
        fecha_pago = min(dt.datetime.combine(self.date, dt.time(12)), now)
        pago = cfdi.Pago(
            fecha=fecha_pago.strftime('%Y-%m-%dT%H:%M:%S'),
            forma_pago=self.forma_pago.code,
            moneda=self.currency.code,
            tipo_cambio=self._mx_tipo_cambio(),
            num_operacion=self.num_operacion,
            documentos=[d.mx_get_documento() for d in self.documentos])
        return cfdi.Comprobante(
            emisor_rfc=company.party.mx_rfc,
            emisor_nombre=company.party.name.upper(),
            emisor_regimen=company.mx_regimen_fiscal.code,
            lugar_expedicion=company.mx_lugar_expedicion.code,
            fecha=now.strftime('%Y-%m-%dT%H:%M:%S'),
            moneda='XXX',
            tipo_comprobante='P',
            serie='P',
            folio=str(self.id),
            conceptos=[cfdi.concepto_pago()],
            pagos=[pago],
            **self.documentos[0].invoice._mx_receptor(uso='CP01'))

    @classmethod
    def _mx_prepare_stamp(cls, pagos):
        pool = Pool()
        Invoice = pool.get('account.invoice')
        Documento = pool.get('mx.cfdi.pago.documento')
        # The installments are numbered by date and one at a time
        for pago in sorted(pagos, key=lambda p: (p.date, p.id)):
            if not pago.mx_cfdi_signed:
                Invoice.lock([d.invoice for d in pago.documentos])
                for documento in pago.documentos:
                    documento.set_balance()
                Documento.save(pago.documentos)
                pago = cls(pago.id)
            super()._mx_prepare_stamp([pago])

    @classmethod
    @ModelView.button
    def mx_stamp(cls, pagos):
        cls._mx_prepare_stamp([
                p for p in pagos
                if not p.mx_cfdi_uuid
                and p.mx_cfdi_state in {None, 'error', 'to_stamp'}])

    @classmethod
    @ModelView.button
    def mx_cancel(cls, pagos):
        for pago in pagos:
            if pago.mx_cfdi_state == 'stamped':
                pago._mx_set_cancel_status(pago._mx_cancel_sat())
        cls.save(pagos)

    @classmethod
    @ModelView.button
    def mx_check_cancel(cls, pagos):
        cls._mx_check_cancel(pagos)


class PagoDocumento(ModelSQL, ModelView):
    __name__ = 'mx.cfdi.pago.documento'
    __string__ = "Paid Invoice of a Payment Complement"

    pago = fields.Many2One(
        'mx.cfdi.pago', "Payment Complement", ondelete='CASCADE',
        required=True, readonly=True)
    invoice = fields.Many2One(
        'account.invoice', "Invoice", ondelete='RESTRICT', required=True,
        readonly=True)
    payment_line = fields.Many2One(
        'account.move.line', "Payment Line", ondelete='RESTRICT',
        required=True, readonly=True)
    currency = fields.Function(fields.Many2One(
            'currency.currency', "Currency"), 'on_change_with_currency')
    amount = Monetary(
        "Amount Paid", currency='currency', digits='currency',
        required=True, readonly=True)
    monto = fields.Function(Monetary(
            "Amount in Payment Currency", currency='payment_currency',
            digits='payment_currency'), 'get_monto')
    payment_currency = fields.Function(fields.Many2One(
            'currency.currency', "Payment Currency"),
        'on_change_with_payment_currency')
    parcialidad = fields.Integer("Installment", readonly=True)
    saldo_anterior = Monetary(
        "Previous Balance", currency='currency', digits='currency',
        readonly=True)
    saldo_insoluto = fields.Function(Monetary(
            "Outstanding Balance", currency='currency', digits='currency'),
        'get_saldo_insoluto')
    fecha = fields.Function(fields.Date("Payment Date"), 'get_pago')
    estado = fields.Function(
        fields.Selection('get_estados', "CFDI State"), 'get_pago')

    @fields.depends('invoice')
    def on_change_with_currency(self, name=None):
        return self.invoice.currency if self.invoice else None

    @fields.depends('pago', '_parent_pago.currency')
    def on_change_with_payment_currency(self, name=None):
        return self.pago.currency if self.pago else None

    def get_monto(self, name):
        try:
            return self._compute_monto()
        except RateError:
            return None

    def _compute_monto(self):
        "Amount of the payment in its own currency"
        pool = Pool()
        Currency = pool.get('currency.currency')
        pago, line = self.pago, self.payment_line
        if pago.currency == self.invoice.currency:
            return self.amount
        company_currency = pago.company.currency
        amount = line.credit - line.debit
        if pago.currency == company_currency:
            return amount
        if company_currency.code == 'MXN':
            return pago.currency.round(amount / pago._mx_tipo_cambio())
        with Transaction().set_context(date=pago.date):
            return Currency.compute(company_currency, amount, pago.currency)

    def get_saldo_insoluto(self, name):
        if self.saldo_anterior is not None:
            return self.saldo_anterior - self.amount

    @classmethod
    def get_estados(cls):
        pool = Pool()
        Pago = pool.get('mx.cfdi.pago')
        return Pago.mx_cfdi_state.selection

    def get_pago(self, name):
        return getattr(
            self.pago, {'fecha': 'date', 'estado': 'mx_cfdi_state'}[name])

    def get_rec_name(self, name):
        return self.invoice.rec_name

    @classmethod
    def compute_amount(cls, invoice, line):
        "Amount of the payment in the currency of the invoice"
        pool = Pool()
        Currency = pool.get('currency.currency')
        if line.second_currency == invoice.currency:
            return abs(line.amount_second_currency)
        with Transaction().set_context(date=line.date):
            return Currency.compute(
                invoice.company.currency, line.credit - line.debit,
                invoice.currency)

    def _is_applied(self):
        "Whether the payment is still applied to the invoice"
        reconciliation = self.payment_line.reconciliation
        if not reconciliation:
            return self.payment_line in self.invoice.payment_lines
        return reconciliation in {
            line.reconciliation for line in self.invoice.lines_to_pay}

    def set_balance(self):
        "Number of installment and balance reported for the payment"
        pool = Pool()
        Invoice = pool.get('account.invoice')
        cls = self.__class__
        invoice = self.invoice
        if not self._is_applied():
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_not_applied',
                    pago=self.pago.rec_name, invoice=invoice.rec_name))
        if invoice.mx_cfdi_state != 'stamped':
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_invoice',
                    pago=self.pago.rec_name, invoice=invoice.rec_name))
        others = cls.search([
                ('invoice', '=', invoice.id),
                ('id', '!=', self.id),
                ('pago.mx_cfdi_state', 'in', ACTIVE),
                ])
        # If a complement was cancelled, the new one takes its number
        numbers = {d.parcialidad for d in others}
        self.parcialidad = next(
            n for n in range(1, len(numbers) + 2) if n not in numbers)
        paid = sum(
            d.amount for d in others if d.parcialidad < self.parcialidad)
        credits = Invoice.search([
                ('lines.origin.invoice', '=', invoice.id,
                    'account.invoice.line'),
                ('mx_cfdi_state', 'in', ['stamped', 'cancel_pending']),
                ('invoice_date', '<=', self.pago.date),
                ])
        credited = -sum(
            c.total_amount for c in credits if c.total_amount < 0)
        self.saldo_anterior = invoice.total_amount - paid - credited
        if self.amount > self.saldo_anterior:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_balance',
                    pago=self.pago.rec_name, invoice=invoice.rec_name,
                    amount=self.amount, balance=self.saldo_anterior))

    def mx_get_documento(self):
        invoice = self.invoice
        return cfdi.PagoDocumento(
            uuid=invoice.mx_cfdi_uuid,
            folio=invoice.number,
            moneda=invoice.currency.code,
            parcialidad=self.parcialidad,
            saldo_anterior=self.saldo_anterior,
            pagado=self.amount,
            monto=(
                self._compute_monto()
                if self.pago.currency != invoice.currency else None),
            impuestos=cfdi.prorate_taxes(
                bytes(invoice.mx_cfdi_xml), self.amount))
