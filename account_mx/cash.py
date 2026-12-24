# This file is part of account_mx.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Taxes on cash basis.

The invoice posts the VAT as not collected or pending payment. When it is paid,
the corresponding part is transferred to the final account, and the base and
the tax are stored with the date of the payment, which is how they are
declared.
"""
from collections import defaultdict
from decimal import Decimal

from sql.aggregate import Min, Sum

from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, dualmethod, fields
from trytond.model.exceptions import AccessError
from trytond.modules.account.exceptions import PeriodNotFoundError
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval, If
from trytond.transaction import Transaction


class TaxCash(ModelSQL, ModelView):
    __name__ = 'account.mx.tax_cash'
    __string__ = "Tax Collected or Paid"

    company = fields.Many2One(
        'company.company', "Company", required=True, readonly=True)
    date = fields.Date("Date", required=True, readonly=True)
    payment_date = fields.Date(
        "Payment Date", required=True, readonly=True,
        help="It differs from the date if the period of the payment was "
            "already closed.")
    invoice = fields.Many2One(
        'account.invoice', "Invoice", required=True, readonly=True,
        ondelete='RESTRICT')
    invoice_tax = fields.Many2One(
        'account.invoice.tax', "Invoice Tax", required=True,
        readonly=True, ondelete='RESTRICT')
    party = fields.Function(
        fields.Many2One(
            'party.party', "Party",
            context={'company': Eval('company', -1)}, depends={'company'}),
        'get_party', searcher='search_party')
    tax = fields.Many2One(
        'account.tax', "Tax", required=True, readonly=True,
        ondelete='RESTRICT')
    currency = fields.Function(fields.Many2One(
            'currency.currency', "Currency"), 'on_change_with_currency')
    base = Monetary(
        "Base", currency='currency', digits='currency', required=True,
        readonly=True)
    amount = Monetary(
        "Tax", currency='currency', digits='currency', required=True,
        readonly=True)
    move = fields.Many2One(
        'account.move', "Move", readonly=True, ondelete='RESTRICT')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('invoice')
        cls._order = [('date', 'DESC'), ('id', 'DESC')]

    @fields.depends('company')
    def on_change_with_currency(self, name=None):
        return self.company.currency if self.company else None

    def get_rec_name(self, name):
        return '%s - %s' % (self.tax.rec_name, self.invoice.rec_name)

    @classmethod
    def search_rec_name(cls, name, clause):
        return ['OR',
            ('tax.rec_name', *clause[1:]),
            ('invoice.rec_name', *clause[1:]),
            ]

    def get_party(self, name):
        return self.invoice.party.id

    @classmethod
    def search_party(cls, name, clause):
        return [('invoice.' + clause[0], *clause[1:])]

    @classmethod
    def copy(cls, records, default=None):
        if records:
            raise AccessError(gettext('account_mx.msg_tax_cash_copy'))
        return super().copy(records, default=default)


class TaxCashSummary(ModelSQL, ModelView):
    __name__ = 'account.mx.tax_cash.summary'
    __string__ = "Taxes Collected and Paid"

    company = fields.Many2One('company.company', "Company")
    type = fields.Selection([
            ('out', "Collected from Customers"),
            ('in', "Paid to Suppliers"),
            ], "Type")
    tax = fields.Many2One('account.tax', "Tax")
    currency = fields.Function(fields.Many2One(
            'currency.currency', "Currency"), 'get_currency')
    base = Monetary("Base", currency='currency', digits='currency')
    amount = Monetary("Tax", currency='currency', digits='currency')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [('type', 'DESC'), ('tax', 'ASC'), ('id', 'ASC')]

    @classmethod
    def table_query(cls):
        pool = Pool()
        TaxCash = pool.get('account.mx.tax_cash')
        Invoice = pool.get('account.invoice')
        context = Transaction().context
        line = TaxCash.__table__()
        invoice = Invoice.__table__()
        where = line.company == context.get('company', -1)
        if context.get('from_date'):
            where &= line.date >= context['from_date']
        if context.get('to_date'):
            where &= line.date <= context['to_date']
        return (line
            .join(invoice, condition=line.invoice == invoice.id)
            .select(
                Min(line.id).as_('id'),
                line.company.as_('company'),
                invoice.type.as_('type'),
                line.tax.as_('tax'),
                cls.base.sql_cast(Sum(line.base)).as_('base'),
                cls.amount.sql_cast(Sum(line.amount)).as_('amount'),
                where=where,
                group_by=[line.company, invoice.type, line.tax]))

    def get_currency(self, name):
        return self.company.currency.id


class TaxCashContext(ModelView):
    __name__ = 'account.mx.tax_cash.context'
    __string__ = "Taxes Period"

    company = fields.Many2One('company.company', "Company", required=True)
    from_date = fields.Date(
        "From Date",
        domain=[
            If(Eval('to_date') & Eval('from_date'),
                ('from_date', '<=', Eval('to_date')),
                ()),
            ])
    to_date = fields.Date(
        "To Date",
        domain=[
            If(Eval('from_date') & Eval('to_date'),
                ('to_date', '>=', Eval('from_date')),
                ()),
            ])

    @classmethod
    def default_company(cls):
        return Transaction().context.get('company')

    @classmethod
    def default_from_date(cls):
        context = Transaction().context
        if 'from_date' in context:
            return context['from_date']
        return Pool().get('ir.date').today().replace(day=1)

    @classmethod
    def default_to_date(cls):
        context = Transaction().context
        if 'to_date' in context:
            return context['to_date']
        return Pool().get('ir.date').today()


class Invoice(metaclass=PoolMeta):
    __name__ = 'account.invoice'

    @classmethod
    def process(cls, invoices):
        super().process(invoices)
        cls.mx_update_tax_cash(invoices)

    @classmethod
    def cancel(cls, invoices):
        super().cancel(invoices)
        cls.mx_update_tax_cash(invoices)

    @classmethod
    def add_payment_lines(cls, payments):
        super().add_payment_lines(payments)
        cls.mx_update_tax_cash(list(payments.keys()))

    @classmethod
    def remove_payment_lines(cls, lines):
        invoices = cls._mx_paid_by(lines)
        super().remove_payment_lines(lines)
        cls.mx_update_tax_cash(invoices)

    @classmethod
    def _mx_paid_by(cls, lines):
        PaymentLine = Pool().get('account.invoice-account.move.line')
        return list({p.invoice for p in PaymentLine.search([
                        ('line', 'in', [int(line) for line in lines])])})

    @dualmethod
    def mx_update_tax_cash(cls, invoices):
        """Post the difference between what was paid and what was transferred.

        It can be called any number of times: it does nothing if nothing
        changed, and it posts the opposite if a payment was removed.
        """
        pool = Pool()
        TaxCash = pool.get('account.mx.tax_cash')
        Move = pool.get('account.move')
        # The user who registers the payment may not have access to create
        # these moves
        with Transaction().set_context(_check_access=False):
            to_save, moves = [], []
            for invoice in cls.browse(list({int(i): i for i in invoices})):
                taxes = [
                    t for t in invoice.taxes
                    if t.tax and t.tax.mx_cash_account]
                if not taxes:
                    continue
                pending = invoice._mx_tax_cash_expected(taxes)
                for record in TaxCash.search([
                            ('invoice', '=', invoice.id)]):
                    amounts = pending[
                        record.invoice_tax, record.payment_date]
                    amounts[0] -= record.base
                    amounts[1] -= record.amount
                by_date = defaultdict(list)
                for (tax, date), (base, amount) in pending.items():
                    if base or amount:
                        by_date[date].append((tax, base, amount))
                for payment_date, amounts in sorted(by_date.items()):
                    period, date = invoice._mx_tax_cash_period(payment_date)
                    move = invoice._mx_tax_cash_move(period, date, amounts)
                    if move:
                        moves.append(move)
                    to_save.extend(TaxCash(
                            company=invoice.company,
                            date=date,
                            payment_date=payment_date,
                            invoice=invoice,
                            invoice_tax=tax,
                            tax=tax.tax,
                            base=base,
                            amount=amount,
                            move=move)
                        for tax, base, amount in amounts)
            Move.save(moves)
            Move.post(moves)
            TaxCash.save(to_save)

    def _mx_payment_shares(self):
        """Return [(date, cumulated share)] of what was paid.

        Everything that settles the invoice counts, also the credit notes: they
        transfer their own taxes in the opposite direction.
        """
        pool = Pool()
        Currency = pool.get('currency.currency')
        if (self.state not in {'posted', 'paid', 'cancelled'}
                or not self.move):
            return []
        if self.state == 'cancelled':
            # An invoice settled with its credit note is also cancelled, with
            # the move of the credit note: both are transferred and offset each
            # other
            credit = self.cancel_move.origin if self.cancel_move else None
            if not isinstance(credit, self.__class__) or credit == self:
                return []
        settled = set(self.reconciliation_lines)
        lines = settled | {
            line for line in self.payment_lines if not line.reconciliation}
        paid = defaultdict(Decimal)
        for line in lines:
            if (line.second_currency
                    and line.second_currency == self.currency):
                amount = line.amount_second_currency
            else:
                with Transaction().set_context(date=self.currency_date):
                    amount = Currency.compute(
                        self.company.currency, line.debit - line.credit,
                        self.currency)
            # An advance counts from the date of the invoice
            date = max(line.move.date, self.move.date)
            paid[date] += amount if self.type == 'in' else -amount
        shares, total = [], Decimal(0)
        for date, amount in sorted(paid.items()):
            total += amount
            share = total / self.total_amount if self.total_amount else 1
            shares.append((date, min(max(share, Decimal(0)), Decimal(1))))
        if self.reconciled:
            # Settled: adjust the rounding and the exchange differences
            date = shares.pop()[0] if shares else self.reconciled
            shares.append((date, Decimal(1)))
        return shares

    def _mx_tax_cash_expected(self, taxes):
        "Return {(tax, payment date): [base, amount]} in company currency"
        pool = Pool()
        Currency = pool.get('currency.currency')
        currency = self.company.currency
        expected = defaultdict(lambda: [Decimal(0), Decimal(0)])
        shares = self._mx_payment_shares()
        for tax in taxes:
            # At the exchange rate of the invoice, as it was posted
            with Transaction().set_context(date=self.currency_date):
                totals = [
                    Currency.compute(self.currency, value, currency)
                    for value in (tax.base, tax.amount)]
            previous = [Decimal(0), Decimal(0)]
            for date, share in shares:
                current = [currency.round(t * share) for t in totals]
                amounts = expected[tax, date]
                for i in range(2):
                    amounts[i] += current[i] - previous[i]
                previous = current
        return expected

    def _mx_tax_cash_period(self, date):
        "Return the open period and date to post a payment of `date`"
        pool = Pool()
        Period = pool.get('account.period')
        Date = pool.get('ir.date')
        try:
            return Period.find(self.company, date=date), date
        except PeriodNotFoundError:
            with Transaction().set_context(company=self.company.id):
                today = Date.today()
            return Period.find(self.company, date=today), today

    def _mx_tax_cash_move(self, period, date, amounts):
        pool = Pool()
        Move = pool.get('account.move')
        Line = pool.get('account.move.line')
        Journal = pool.get('account.journal')
        ModelData = pool.get('ir.model.data')
        lines = []
        for tax, _, amount in amounts:
            cash_account = tax.tax.mx_cash_account
            if not amount or cash_account == tax.account:
                continue
            if self.type == 'out':
                amount = -amount
            for account, balance in [
                    (tax.account, -amount), (cash_account, amount)]:
                line = Line(account=account, description=tax.description)
                line.debit = max(balance, Decimal(0))
                line.credit = max(-balance, Decimal(0))
                if account.party_required:
                    line.party = self.party
                lines.append(line)
        if lines:
            return Move(
                company=self.company,
                journal=Journal(
                    ModelData.get_id('account_mx', 'journal_tax_cash')),
                period=period,
                date=date,
                origin=self,
                description=gettext(
                    'account_mx.msg_tax_cash_'
                    + ('received' if self.type == 'out' else 'paid'),
                    invoice=self.rec_name, party=self.party.rec_name),
                lines=lines)


class Reconciliation(metaclass=PoolMeta):
    __name__ = 'account.move.reconciliation'

    @classmethod
    def on_modification(cls, mode, reconciliations, field_names=None):
        Invoice = Pool().get('account.invoice')
        super().on_modification(
            mode, reconciliations, field_names=field_names)
        # A cancelled payment is reconciled with its cancellation, not with the
        # invoice
        invoices = Invoice._mx_paid_by(
            [line for r in reconciliations for line in r.lines])
        if invoices:
            Invoice.__queue__.mx_update_tax_cash(invoices)
