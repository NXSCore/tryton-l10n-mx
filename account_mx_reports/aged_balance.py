# This file is part of account_mx_reports.  The COPYRIGHT file at the top
# level of this repository contains the full copyright notices and license
# terms.
"""Aged balance of customers and suppliers, by document."""
from collections import defaultdict
from decimal import Decimal
from itertools import groupby

from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from sql import Null
from sql.aggregate import Max, Min, Sum
from sql.conditionals import Case, Coalesce
from sql.functions import Round

from trytond import backend
from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, fields
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool
from trytond.pyson import Eval, PYSONEncoder
from trytond.tools import sqlite_apply_types
from trytond.transaction import Transaction
from trytond.wizard import StateAction, StateTransition, Wizard

from .exceptions import StatementError
from .statement import PeriodReport, StatementContext, XLSXReport

ZERO = Decimal(0)
# Last day overdue of each term, the last term has no limit
DAYS = [0, 30, 60, 90]
TERMS = ['not_due', 'term1', 'term2', 'term3', 'term4']


def age(lines, date):
    """Return the oldest due date and the balance of each term.

    The lines are (due date, amount).  The negative amounts are payments, or
    credits, and settle first the oldest due dates. What exceeds the debt is
    not overdue.
    """
    credit = -sum((a for _, a in lines if a < 0), ZERO)
    terms, oldest = [ZERO] * len(TERMS), None
    for due, amount in sorted(x for x in lines if x[1] > 0):
        applied = min(credit, amount)
        credit -= applied
        amount -= applied
        if not amount:
            continue
        oldest = oldest or due
        days = (date - due).days
        terms[sum(days > limit for limit in DAYS)] += amount
    terms[0] -= credit
    return oldest, terms


class AgedBalance(ModelSQL, ModelView):
    __name__ = 'account.mx.aged_balance'
    __string__ = "Aged Balance by Document"

    company = fields.Many2One('company.company', "Company")
    party = fields.Many2One(
        'party.party', "Party",
        context={
            'company': Eval('company', -1),
            },
        depends=['company'])
    invoice = fields.Many2One('account.invoice', "Invoice")
    move = fields.Many2One('account.move', "Move")
    document = fields.Function(fields.Char("Document"), 'get_document')
    date = fields.Function(fields.Date("Date"), 'get_document')
    due_date = fields.Function(fields.Date(
            "Due Date",
            help="The oldest one that is not paid."), 'get_ages')
    days = fields.Function(fields.Integer("Days Overdue"), 'get_ages')
    currency = fields.Function(fields.Many2One(
            'currency.currency', "Currency"), 'get_currency')
    original_currency = fields.Function(fields.Many2One(
            'currency.currency', "Original Currency"), 'get_ages')
    original_balance = fields.Function(Monetary(
            "Original Balance", currency='original_currency',
            digits='original_currency'), 'get_ages')
    not_due = fields.Function(Monetary(
            "Not Due", currency='currency', digits='currency'), 'get_ages')
    term1 = fields.Function(Monetary(
            "1 to 30 Days", currency='currency', digits='currency'),
        'get_ages')
    term2 = fields.Function(Monetary(
            "31 to 60 Days", currency='currency', digits='currency'),
        'get_ages')
    term3 = fields.Function(Monetary(
            "61 to 90 Days", currency='currency', digits='currency'),
        'get_ages')
    term4 = fields.Function(Monetary(
            "More than 90 Days", currency='currency', digits='currency'),
        'get_ages')
    balance = Monetary("Balance", currency='currency', digits='currency')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [('party', 'ASC'), ('id', 'ASC')]

    @classmethod
    def _date(cls):
        return (Transaction().context.get('to_date')
            or Pool().get('ir.date').today())

    @classmethod
    def _sign(cls):
        "The debts are positive for customers and for suppliers"
        return -1 if Transaction().context.get('type') == 'supplier' else 1

    @classmethod
    def _lines(cls, open_only=True):
        """Query of the lines receivable or payable at the date.

        The lines of an invoice, also its payments, have the same document.
        """
        pool = Pool()
        context = Transaction().context
        AccountType = pool.get('account.account.type')
        line = pool.get('account.move.line').__table__()
        move = pool.get('account.move').__table__()
        account = pool.get('account.account').__table__()
        type_ = AccountType.__table__()
        debit_type = AccountType.__table__()
        credit_type = AccountType.__table__()
        reconciled_line = pool.get('account.move.line').__table__()
        reconciled_move = pool.get('account.move').__table__()
        invoice = pool.get('account.invoice').__table__()
        payment = pool.get('account.invoice-account.move.line').__table__()
        additional = pool.get(
            'account.invoice-additional-account.move').__table__()

        date = cls._date()
        kind = (
            'payable' if context.get('type') == 'supplier' else 'receivable')
        where = (
            (move.company == context.get('company', -1))
            & (move.date <= date)
            & (getattr(type_, kind)
                | (getattr(debit_type, kind) & (line.debit != 0))
                | (getattr(credit_type, kind) & (line.credit != 0))))
        if context.get('posted', True):
            where &= move.state == 'posted'
        if context.get('party'):
            where &= line.party == context['party']
        # The date of the reconciliation is the last maturity date, so it can
        # be later than that of the moves that settle the debt
        reconciliation = (reconciled_line
            .join(reconciled_move,
                condition=reconciled_line.move == reconciled_move.id)
            .select(
                reconciled_line.reconciliation.as_('id'),
                Max(reconciled_move.date).as_('date'),
                where=reconciled_line.reconciliation != Null,
                group_by=reconciled_line.reconciliation))
        if open_only:
            where &= (
                (line.reconciliation == Null) | (reconciliation.date > date))
        document = Coalesce(
            payment.invoice, invoice.id,
            # A move can be added to several invoices
            additional.select(
                Min(additional.invoice),
                where=additional.move == line.move))
        return (line
            .join(move, condition=line.move == move.id)
            .join(account, condition=line.account == account.id)
            .join(type_, condition=account.type == type_.id)
            .join(debit_type, 'LEFT',
                condition=account.debit_type == debit_type.id)
            .join(credit_type, 'LEFT',
                condition=account.credit_type == credit_type.id)
            .join(reconciliation, 'LEFT',
                condition=line.reconciliation == reconciliation.id)
            .join(invoice, 'LEFT', condition=invoice.move == line.move)
            .join(payment, 'LEFT', condition=payment.line == line.id)
            .select(
                line.id.as_('id'),
                move.company.as_('company'),
                line.party.as_('party'),
                document.as_('invoice'),
                line.move.as_('move'),
                Coalesce(line.maturity_date, move.date).as_('due'),
                (line.debit - line.credit).as_('amount'),
                line.second_currency.as_('second_currency'),
                line.amount_second_currency.as_('amount_second_currency'),
                where=where))

    @classmethod
    def table_query(cls):
        line = cls._lines()
        # Without invoice each line is a document
        other = Case((line.invoice == Null, line.id), else_=Null)
        balance = Sum(line.amount) * cls._sign()
        return line.select(
            Min(line.id).as_('id'),
            line.company.as_('company'),
            line.party.as_('party'),
            line.invoice.as_('invoice'),
            Min(line.move).as_('move'),
            cls.balance.sql_cast(balance).as_('balance'),
            group_by=[line.company, line.party, line.invoice, other],
            # SQLite adds up floats
            having=Round(Sum(line.amount), 6) != 0)

    def get_rec_name(self, name):
        return self.document

    @classmethod
    def get_document(cls, records, names):
        result = {n: {} for n in names}
        for record in records:
            invoice, move = record.invoice, record.move
            values = {
                'document': (
                    invoice.rec_name if invoice
                    else ' '.join(filter(None, [
                                move.number, move.description]))
                    or move.rec_name),
                'date': invoice and invoice.invoice_date or move.date,
                }
            for name in names:
                result[name][record.id] = values[name]
        return result

    def get_currency(self, name):
        return self.company.currency.id

    @classmethod
    def get_ages(cls, records, names):
        query = cls._lines()
        if backend.name == 'sqlite':
            sqlite_apply_types(query, [
                    None, None, None, None, None, 'DATE', 'NUMERIC', None,
                    'NUMERIC'])
        cursor = Transaction().connection.cursor()
        cursor.execute(*query)
        documents = defaultdict(list)
        for id_, _, party, invoice, _, *values in cursor:
            documents[party, invoice, None if invoice else id_].append(
                (id_, *values))
        # The id of the record is that of its first line
        documents = {
            min(x[0] for x in lines): lines for lines in documents.values()}

        date, sign = cls._date(), cls._sign()
        result = {n: {} for n in names}
        for record in records:
            lines = documents.get(record.id, [])
            due_date, terms = age(
                [(due, amount * sign) for _, due, amount, *_ in lines], date)
            currencies = {x[3] for x in lines}
            if len(currencies) == 1 and None not in currencies:
                original_currency, = currencies
                original_balance = sum((x[4] for x in lines), ZERO) * sign
            else:
                original_currency = record.company.currency.id
                original_balance = record.balance
            values = {
                'due_date': due_date,
                'days': (
                    max((date - due_date).days, 0) if due_date else None),
                'original_currency': original_currency,
                'original_balance': original_balance,
                **dict(zip(TERMS, terms)),
                }
            for name in names:
                result[name][record.id] = values[name]
        return result

    @classmethod
    def account_balance(cls):
        "Balance of the receivable or payable accounts"
        line = cls._lines(open_only=False)
        query = line.select(Sum(line.amount).as_('amount'))
        if backend.name == 'sqlite':
            sqlite_apply_types(query, ['NUMERIC'])
        cursor = Transaction().connection.cursor()
        cursor.execute(*query)
        amount, = cursor.fetchone()
        return (amount or ZERO) * cls._sign()


class AgedBalanceContext(ModelView):
    __name__ = 'account.mx.aged_balance.context'
    __string__ = "Aged Balance Context"

    company = fields.Many2One('company.company', "Company", required=True)
    type = fields.Selection([
            ('customer', "Customers"),
            ('supplier', "Suppliers"),
            ], "Type", required=True)
    to_date = fields.Date("Date", required=True)
    party = fields.Many2One(
        'party.party', "Party",
        context={
            'company': Eval('company', -1),
            },
        depends=['company'])
    posted = fields.Boolean(
        "Posted Move", help="Only include posted moves.")
    detail = fields.Boolean(
        "Detail Documents", help="Print the documents of each party.")

    default_company = StatementContext.default_company
    default_posted = StatementContext.default_posted

    @classmethod
    def default_type(cls):
        return Transaction().context.get('type', 'customer')

    @classmethod
    def default_to_date(cls):
        context = Transaction().context
        return context.get('to_date') or Pool().get('ir.date').today()

    @classmethod
    def default_party(cls):
        return Transaction().context.get('party')

    @classmethod
    def default_detail(cls):
        return Transaction().context.get('detail', True)


class OpenAgedBalance(Wizard):
    __name__ = 'account.mx.aged_balance.open'
    start = StateTransition()
    invoice = StateAction('account_invoice.act_invoice_form')
    move = StateAction('account.act_move_form')

    def transition_start(self):
        return 'invoice' if self.record.invoice else 'move'

    def _open(self, action, record):
        action['pyson_domain'] = PYSONEncoder().encode(
            [('id', '=', record.id)])
        return action, {'res_id': [record.id]}

    def do_invoice(self, action):
        return self._open(action, self.record.invoice)

    def do_move(self, action):
        return self._open(action, self.record.move)


class AgedBalanceReport(PeriodReport):
    __name__ = 'account.mx.aged_balance'

    @classmethod
    def get_title(cls):
        type_ = Transaction().context.get('type', 'customer')
        return gettext('account_mx_reports.msg_aged_balance_' + type_)

    @classmethod
    def get_context(cls, records, header, data):
        pool = Pool()
        Company = pool.get('company.company')
        AgedBalance = pool.get('account.mx.aged_balance')
        context = super().get_context(records, header, data)
        t_context = Transaction().context
        if not t_context.get('to_date') or not t_context.get('company'):
            raise StatementError(
                gettext('account_mx_reports.msg_statement_missing'))
        company = Company(t_context['company'])
        currency = company.currency
        context['company'] = company
        context['title'] = cls.get_title()
        context['subtitle'] = gettext(
            'account_mx_reports.msg_statement_at_date',
            date=cls.format_date(t_context['to_date']))
        context['currency_name'] = gettext(
            'account_mx_reports.msg_statement_currency',
            currency=currency.name)
        context['detail'] = t_context.get('detail', True)

        def label(name):
            return gettext('account_mx_reports.msg_aged_balance_' + name)

        names = [*TERMS, 'balance']
        context['headers'] = {
            name: label(name) for name in [
                'party', 'document', 'date', 'due_date', 'days', 'original',
                'currency', *names]}
        context['amounts'] = names

        def values(record):
            return [getattr(record, n) for n in names]

        context['values'] = values

        def add_up(records):
            return [sum(x, ZERO) for x in zip(*map(values, records))] or (
                [ZERO] * len(names))

        records = AgedBalance.search([])
        context['foreign'] = any(
            r.original_currency != currency for r in records)
        context['parties'] = [
            (party.rec_name if party else label('no_party'),
                add_up(documents), documents)
            for party, documents in (
                (party, list(documents)) for party, documents in groupby(
                    records, key=lambda r: r.party))]
        context['total_name'] = label('total')
        context['totals'] = add_up(records)
        balance = AgedBalance.account_balance()
        context['checks'] = [
            (label('accounts'), balance),
            (label('difference'), context['totals'][-1] - balance),
            ]
        context['number'] = lambda value, currency=currency: (
            cls.format_number(value, None, digits=currency.digits))
        context['format_day'] = lambda value: (
            cls.format_date(value) if value else '')
        return context


class AgedBalanceXLSX(XLSXReport, AgedBalanceReport):
    __name__ = 'account.mx.aged_balance.xlsx'

    @classmethod
    def fill(cls, sheet, context):
        cls.write_titles(sheet, context, context['title'])
        columns = ['party']
        if context['detail']:
            columns += [
                'document', 'date', 'due_date', 'days', 'currency',
                'original']
        first = len(columns)
        columns += context['amounts']
        cls.write_headers(sheet, [context['headers'][n] for n in columns])
        number_format = cls.number_format(context['company'].currency)

        def add(name, amounts, document=None, bold=False):
            values = [name]
            if context['detail']:
                values += [
                    document.document, document.date, document.due_date,
                    document.days, document.original_currency.code,
                    document.original_balance] if document else [None] * 6
            sheet.append(values + amounts)
            row = sheet[sheet.max_row]
            for cell in row[first:]:
                cell.number_format = number_format
            if document:
                row[first - 1].number_format = cls.number_format(
                    document.original_currency)
            if bold:
                for cell in row:
                    cell.font = Font(bold=True)

        for name, amounts, documents in context['parties']:
            if context['detail']:
                # The name on each row allows to filter
                for document in documents:
                    add(name, context['values'](document), document)
            else:
                add(name, amounts)
        add(context['total_name'], context['totals'], bold=True)
        empty = [None] * (len(context['amounts']) - 1)
        for name, amount in context['checks']:
            add(name, empty + [amount])
        widths = {'party': 40, 'document': 28, 'days': 10, 'currency': 10}
        for i, name in enumerate(columns, 1):
            sheet.column_dimensions[get_column_letter(i)].width = (
                widths.get(name, 16))
