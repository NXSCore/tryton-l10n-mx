# This file is part of account_mx_reports.  The COPYRIGHT file at the top
# level of this repository contains the full copyright notices and license
# terms.
from decimal import Decimal

from sql import Literal
from sql.aggregate import Sum
from sql.conditionals import Case, Coalesce
from sql.functions import CharLength

from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, fields
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool
from trytond.transaction import Transaction

from .exceptions import StatementError
from .statement import Balances, PeriodReport, StatementContext, XLSXReport


class TrialBalance(ModelSQL, ModelView):
    __name__ = 'account.mx.trial_balance'
    __string__ = "Trial Balance"

    company = fields.Many2One('company.company', "Company")
    account = fields.Many2One('account.account', "Account")
    code = fields.Char("Code")
    sat_code = fields.Many2One('mx.sat.codigo_agrupador', "SAT Code")
    nature = fields.Function(fields.Selection([
                ('D', "Debit"),
                ('A', "Credit"),
                ], "Nature"), 'get_nature')
    level = fields.Function(fields.Integer("Level"), 'get_level')
    currency = fields.Function(fields.Many2One(
            'currency.currency', "Currency"), 'get_currency')
    opening_debit = Monetary(
        "Opening Debit", currency='currency', digits='currency')
    debit = Monetary("Debit", currency='currency', digits='currency')
    credit = Monetary("Credit", currency='currency', digits='currency')
    opening = fields.Function(Monetary(
            "Opening Balance", currency='currency', digits='currency'),
        'get_balance')
    closing = fields.Function(Monetary(
            "Closing Balance", currency='currency', digits='currency'),
        'get_balance')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [('code', 'ASC'), ('id', 'ASC')]

    @classmethod
    def table_query(cls):
        pool = Pool()
        context = Transaction().context
        account = pool.get('account.account').__table__()
        parent = pool.get('account.account').__table__()
        child = pool.get('account.account').__table__()
        line = pool.get('account.move.line').__table__()
        move = pool.get('account.move').__table__()
        journal = pool.get('account.journal').__table__()
        sat_code = pool.get('mx.sat.codigo_agrupador').__table__()

        from_date, to_date = context.get('from_date'), context.get('to_date')
        company = context.get('company', -1)
        moves = move.company == company
        if to_date:
            moves &= move.date <= to_date
        if context.get('posted', True):
            moves &= move.state == 'posted'
        before = move.date < from_date if from_date else Literal(False)
        if not context.get('closing_moves'):
            # The closing of the period itself would leave it without result
            moves &= before | (journal.type != 'situation')
        sums = (line
            .join(move, condition=line.move == move.id)
            .join(journal, condition=move.journal == journal.id)
            .select(
                line.account.as_('account'),
                Sum(Case((before, line.debit - line.credit), else_=0)).as_(
                    'opening'),
                Sum(Case((before, 0), else_=line.debit)).as_('debit'),
                Sum(Case((before, 0), else_=line.credit)).as_('credit'),
                where=moves,
                group_by=line.account))

        where = (account.company == company) & (account.parent != None)
        detail = context.get('accounts', 'sub')
        if detail == 'major':
            where &= CharLength(sat_code.code) == 3
        elif detail == 'sub':
            where &= (
                (account.mx_codigo_agrupador != None)
                & (Coalesce(parent.mx_codigo_agrupador, -1)
                    != account.mx_codigo_agrupador))
        having = None
        if not context.get('empty_accounts'):
            having = Sum(sums.debit) + Sum(sums.credit) > 0
            having |= Sum(sums.opening) != 0
        return (account
            .join(child,
                condition=(child.company == account.company)
                & (child.left >= account.left)
                & (child.right <= account.right))
            .join(parent, type_='LEFT',
                condition=account.parent == parent.id)
            .join(sat_code, type_='LEFT',
                condition=account.mx_codigo_agrupador == sat_code.id)
            .join(sums, type_='LEFT', condition=sums.account == child.id)
            .select(
                account.id.as_('id'),
                account.company.as_('company'),
                account.id.as_('account'),
                account.code.as_('code'),
                account.mx_codigo_agrupador.as_('sat_code'),
                cls.opening_debit.sql_cast(
                    Coalesce(Sum(sums.opening), 0)).as_('opening_debit'),
                cls.debit.sql_cast(
                    Coalesce(Sum(sums.debit), 0)).as_('debit'),
                cls.credit.sql_cast(
                    Coalesce(Sum(sums.credit), 0)).as_('credit'),
                where=where,
                group_by=[
                    account.id, account.company, account.code,
                    account.mx_codigo_agrupador],
                having=having))

    def get_rec_name(self, name):
        return self.account.rec_name

    def get_nature(self, name):
        account = self.account
        if account.mx_codigo_agrupador:
            return account.mx_naturaleza_used
        # Groups without SAT code
        return 'A' if (account.code or '')[:1] in {'2', '3', '4'} else 'D'

    def get_level(self, name):
        "The depth among the accounts with SAT code"
        level, parent = 0, self.account.parent
        while parent:
            if parent.mx_codigo_agrupador:
                level += 1
            parent = parent.parent
        return level

    def get_currency(self, name):
        return self.company.currency.id

    @classmethod
    def get_balance(cls, records, names):
        result = {n: {} for n in names}
        for record in records:
            sign = -1 if record.nature == 'A' else 1
            values = {
                # Adding 0 prevents to display -0.00
                'opening': record.opening_debit * sign + 0,
                'closing': (
                    record.opening_debit + record.debit - record.credit)
                * sign + 0,
                }
            for name in names:
                result[name][record.id] = values[name]
        return result


class TrialBalanceContext(ModelView):
    __name__ = 'account.mx.trial_balance.context'
    __string__ = "Trial Balance Context"

    company = fields.Many2One('company.company', "Company", required=True)
    from_date = fields.Date("From Date", required=True)
    to_date = fields.Date("To Date", required=True)
    accounts = fields.Selection([
            ('major', "Major Accounts"),
            ('sub', "Subaccounts"),
            ('all', "All"),
            ], "Accounts", required=True)
    posted = fields.Boolean(
        "Posted Move", help="Only include posted moves.")
    empty_accounts = fields.Boolean("Accounts without Balance")
    closing_moves = fields.Boolean(
        "Closing Moves",
        help="Include the moves that close the fiscal year in the period.")

    default_company = StatementContext.default_company
    default_posted = StatementContext.default_posted

    @classmethod
    def default_from_date(cls):
        context = Transaction().context
        if context.get('from_date'):
            return context['from_date']
        return Pool().get('ir.date').today().replace(day=1)

    @classmethod
    def default_to_date(cls):
        context = Transaction().context
        return context.get('to_date') or Pool().get('ir.date').today()

    @classmethod
    def default_accounts(cls):
        return Transaction().context.get('accounts', 'sub')

    @classmethod
    def default_empty_accounts(cls):
        return Transaction().context.get('empty_accounts', False)

    @classmethod
    def default_closing_moves(cls):
        return Transaction().context.get('closing_moves', False)


class TrialBalanceReport(PeriodReport):
    __name__ = 'account.mx.trial_balance'

    @classmethod
    def get_title(cls):
        return gettext('account_mx_reports.msg_trial_balance')

    @classmethod
    def get_context(cls, records, header, data):
        pool = Pool()
        Company = pool.get('company.company')
        TrialBalance = pool.get('account.mx.trial_balance')
        context = super().get_context(records, header, data)
        t_context = Transaction().context
        if not t_context.get('from_date') or not t_context.get('to_date'):
            raise StatementError(
                gettext('account_mx_reports.msg_statement_missing'))
        company = Company(t_context['company'])
        context['company'] = company
        context['subtitle'] = gettext(
            'account_mx_reports.msg_statement_period',
            from_date=cls.format_date(t_context['from_date']),
            to_date=cls.format_date(t_context['to_date']))
        context['currency_name'] = gettext(
            'account_mx_reports.msg_statement_currency',
            currency=company.currency.name)
        context['title'] = cls.get_title()
        context['headers'] = [
            gettext('account_mx_reports.msg_trial_balance_' + name)
            for name in [
                'code', 'account', 'opening', 'debit', 'credit', 'closing']]
        context['rows'] = [
            (r.level, r.account.code, r.account.name,
                [r.opening, r.debit, r.credit, r.closing])
            for r in TrialBalance.search([])]
        # The rows of the accounts include their children
        balances = Balances(
            company.id, t_context['from_date'], t_context['to_date'],
            posted=t_context.get('posted', True))
        moves = balances.period(closing=bool(t_context.get('closing_moves')))
        context['totals'] = [
            sum(amounts, Decimal(0))
            for amounts in (zip(*moves.values()) if moves else [(), ()])]
        context['total_name'] = gettext(
            'account_mx_reports.msg_trial_balance_total')
        context['number'] = lambda value: cls.format_number(
            value, None, digits=company.currency.digits)
        return context


class TrialBalanceXLSX(XLSXReport, TrialBalanceReport):
    __name__ = 'account.mx.trial_balance.xlsx'

    @classmethod
    def fill(cls, sheet, context):
        cls.write_titles(sheet, context, context['title'])
        cls.write_headers(sheet, context['headers'])
        number_format = cls.number_format(context['company'].currency)
        rows = [
            [code, name] + values
            for _, code, name, values in context['rows']]
        rows.append(
            [None, context['total_name'], None, *context['totals'], None])
        for values in rows:
            sheet.append(values)
            for cell in sheet[sheet.max_row][2:]:
                cell.number_format = number_format
        for letter, width in zip('ABCDEF', [14, 55, 18, 18, 18, 18]):
            sheet.column_dimensions[letter].width = width
