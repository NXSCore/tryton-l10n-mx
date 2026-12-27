# This file is part of account_mx_reports.  The COPYRIGHT file at the top
# level of this repository contains the full copyright notices and license
# terms.
"""Financial statements defined by lines.

Each line takes its amount from accounts, chosen by their SAT grouping code,
or from a formula on other lines. Users can edit the statements or copy them.
"""
import datetime as dt
import io
import re
from collections import defaultdict
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from sql.aggregate import Sum

from trytond import backend
from trytond.i18n import gettext
from trytond.model import (
    DeactivableMixin, ModelSQL, ModelView, Unique, fields, sequence_ordered)
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool
from trytond.pyson import Bool, Eval, If, PYSONEncoder
from trytond.report import Report
from trytond.tools import sqlite_apply_types
from trytond.transaction import Transaction
from trytond.wizard import StateAction, Wizard

from .exceptions import (
    StatementCodesError, StatementError, StatementFormulaError)

ZERO = Decimal(0)
_CODE = r'\d{3}(?:\.\d{2})?'
_CODES = re.compile(r'(!)?(%s)(?:-(%s))?$' % (_CODE, _CODE))
_NAME = r'[A-Za-z_]\w*'
_FORMULA = re.compile(r'\s*[+-]?\s*%s(?:\s*[+-]\s*%s)*\s*$' % (_NAME, _NAME))
_TERM = re.compile(r'([+-]?)\s*(%s)' % _NAME)


def parse_codes(codes):
    """Return a function that tells if a SAT code is selected.

    "101-103, 105, !105.02" selects 101 to 103 and 105, except 105.02. A code
    includes its subcodes.
    """
    include, exclude = [], []
    for token in re.split(r'[,\s]+', (codes or '').strip()):
        if not token:
            continue
        match = _CODES.match(token)
        if not match:
            raise ValueError(token)
        negative, first, last = match.groups()
        (exclude if negative else include).append((first, last or first))

    def match(code, ranges):
        return any(
            first <= code[:len(first)] and code[:len(last)] <= last
            for first, last in ranges)
    return lambda code: match(code, include) and not match(code, exclude)


def parse_formula(formula):
    "Return the list of (sign, line code)"
    if not _FORMULA.match(formula or ''):
        raise ValueError(formula)
    return [
        (-1 if sign == '-' else 1, code)
        for sign, code in _TERM.findall(formula)]


class Statement(DeactivableMixin, ModelSQL, ModelView):
    __name__ = 'account.mx.statement'
    __string__ = "Financial Statement"

    name = fields.Char("Name", required=True, translate=True)
    kind = fields.Selection([
            ('position', "Financial Position"),
            ('income', "Comprehensive Income"),
            ('equity', "Changes in Equity"),
            ('cash_flow', "Cash Flows"),
            ('other', "Other"),
            ], "Kind", required=True)
    company = fields.Many2One(
        'company.company', "Company",
        help="Leave empty to make the statement available to all companies.")
    at_date = fields.Boolean(
        "At Date",
        help="Check to present the statement at a date instead of for a "
        "period.")
    percentage_code = fields.Char(
        "Percentage Base",
        help="The code of the line that represents 100%.")
    note = fields.Text(
        "Note", translate=True, help="Printed at the bottom of the statement.")
    lines = fields.One2Many(
        'account.mx.statement.line', 'statement', "Lines")
    columns = fields.One2Many(
        'account.mx.statement.column', 'statement', "Columns",
        help="Leave empty to print a single column of amounts.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order.insert(0, ('name', 'ASC'))

    @classmethod
    def default_kind(cls):
        return 'other'


class _AccountsMixin:
    __slots__ = ()

    codes = fields.Char(
        "SAT Codes",
        help="The SAT grouping codes of the accounts.\n"
        'For example: "101-103, 105, !105.02" for 101 to 103 and 105 but not '
        "105.02.")
    result = fields.Selection([
            (None, ""),
            ('all', "All"),
            ('year', "Of the Fiscal Year"),
            ('previous', "Of Previous Fiscal Years"),
            ], "Result not Closed",
        help="Add the income less the expenses not yet transferred to "
        "equity.")

    @classmethod
    def validate_fields(cls, records, field_names):
        super().validate_fields(records, field_names)
        cls.check_codes(records, field_names)

    @classmethod
    def check_codes(cls, records, field_names=None):
        if field_names and 'codes' not in field_names:
            return
        for record in records:
            try:
                parse_codes(record.codes)
            except ValueError as error:
                raise StatementCodesError(gettext(
                        'account_mx_reports.msg_statement_codes',
                        record=record.rec_name, codes=str(error))) from error

    @property
    def result_parts(self):
        if self.result == 'all':
            return {'year', 'previous'}
        return {self.result} if self.result else set()


class StatementColumn(
        _AccountsMixin, sequence_ordered(), ModelSQL, ModelView):
    __name__ = 'account.mx.statement.column'
    __string__ = "Financial Statement Column"

    statement = fields.Many2One(
        'account.mx.statement', "Statement", required=True,
        ondelete='CASCADE')
    name = fields.Char("Name", required=True, translate=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('statement')
        cls.codes.help = (
            "The SAT grouping codes of the accounts.\n"
            "Leave empty, also the result, for a total column.")


class StatementLine(
        _AccountsMixin, sequence_ordered(), ModelSQL, ModelView):
    __name__ = 'account.mx.statement.line'
    __string__ = "Financial Statement Line"

    _accounts_states = {
        'invisible': Eval('type') != 'accounts',
        }

    statement = fields.Many2One(
        'account.mx.statement', "Statement", required=True,
        ondelete='CASCADE')
    name = fields.Char("Name", required=True, translate=True)
    code = fields.Char(
        "Code", help="Identifies the line in the formulas.",
        states={'invisible': Eval('type') == 'title'})
    type = fields.Selection([
            ('title', "Title"),
            ('accounts', "Accounts"),
            ('formula', "Formula"),
            ], "Type", required=True)
    measure = fields.Selection([
            ('closing', "Closing Balance"),
            ('opening', "Opening Balance"),
            ('change', "Change of the Period"),
            ('debit', "Debit of the Period"),
            ('credit', "Credit of the Period"),
            ], "Measure",
        states={
            'required': Eval('type') == 'accounts',
            **_accounts_states,
            })
    sign = fields.Selection([
            ('debit', "Debit - Credit"),
            ('credit', "Credit - Debit"),
            ], "Sign",
        states={
            'required': Eval('type') == 'accounts',
            'invisible': (
                (Eval('type') != 'accounts')
                | Eval('measure').in_(['debit', 'credit'])),
            })
    accounts = fields.Many2Many(
        'account.mx.statement.line-account.account', 'line', 'account',
        "Accounts",
        domain=[
            ('type', '!=', None),
            If(Eval('statement_company'),
                ('company', '=', Eval('statement_company', -1)),
                ()),
            ],
        states=_accounts_states,
        help="Added to those of the SAT codes. The SAT codes of the other "
        "lines no longer include them.")
    counterpart_codes = fields.Char(
        "Counterpart SAT Codes",
        states={
            'invisible': (
                (Eval('type') != 'accounts')
                | Eval('measure').in_(['opening', 'closing'])),
            },
        help="Only the moves that also have a line in these accounts.")
    formula = fields.Char(
        "Formula",
        states={
            'required': Eval('type') == 'formula',
            'invisible': Eval('type') != 'formula',
            },
        help='Add or subtract other lines by code, for example: "A + B - C".')
    level = fields.Integer(
        "Level", required=True,
        domain=[('level', '>=', 0), ('level', '<=', 5)],
        help="The indentation of the name.")
    total = fields.Boolean("Total", help="Print it highlighted.")
    show = fields.Selection([
            ('always', "Always"),
            ('not_zero', "If not Zero"),
            ('never', "Never"),
            ], "Print", required=True)

    statement_company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_statement_company')
    label = fields.Function(
        fields.Char("Name", strip=False), 'get_label')
    currency = fields.Function(fields.Many2One(
            'currency.currency', "Currency"), 'get_currency')
    amount = fields.Function(Monetary(
            "Amount", currency='currency', digits='currency',
            states={'invisible': Eval('type') == 'title'}), 'get_amounts')
    percentage = fields.Function(fields.Numeric(
            "Percentage", digits=(None, 4),
            states={'invisible': Eval('type') == 'title'}), 'get_amounts')
    amount_comparison = fields.Function(Monetary(
            "Comparison", currency='currency', digits='currency',
            states={'invisible': ~Eval('context', {}).get('comparison')}),
        'get_amounts')
    difference = fields.Function(Monetary(
            "Difference", currency='currency', digits='currency',
            states={'invisible': ~Eval('context', {}).get('comparison')}),
        'get_amounts')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('statement')
        t = cls.__table__()
        cls._sql_constraints.append(
            ('code_unique', Unique(t, t.statement, t.code),
                'account_mx_reports.msg_statement_line_code_unique'))
        for name in ['codes', 'result']:
            getattr(cls, name).states = cls._accounts_states

    @classmethod
    def view_attributes(cls):
        no_comparison = ~Eval('comparison', False)
        return super().view_attributes() + [
            ('/tree/field[@name="%s"]' % name,
                'tree_invisible', no_comparison)
            for name in ['amount_comparison', 'difference']]

    @classmethod
    def default_type(cls):
        return 'accounts'

    @classmethod
    def default_measure(cls):
        return 'closing'

    @classmethod
    def default_sign(cls):
        return 'debit'

    @classmethod
    def default_level(cls):
        return 0

    @classmethod
    def default_show(cls):
        return 'always'

    @fields.depends('statement', '_parent_statement.company')
    def on_change_with_statement_company(self, name=None):
        return self.statement.company if self.statement else None

    @classmethod
    def validate_fields(cls, lines, field_names):
        super().validate_fields(lines, field_names)
        cls.check_formula(lines, field_names)
        if field_names is None or 'counterpart_codes' in field_names:
            for line in lines:
                try:
                    parse_codes(line.counterpart_codes)
                except ValueError as error:
                    raise StatementCodesError(gettext(
                            'account_mx_reports.msg_statement_codes',
                            record=line.rec_name,
                            codes=str(error))) from error

    @classmethod
    def check_formula(cls, lines, field_names=None):
        if field_names and not (field_names & {'formula', 'type'}):
            return
        for line in lines:
            if line.type != 'formula':
                continue
            try:
                parse_formula(line.formula)
            except ValueError as error:
                raise StatementFormulaError(gettext(
                        'account_mx_reports.msg_statement_formula',
                        line=line.rec_name, formula=line.formula)) from error

    def get_label(self, name):
        return '\N{NO-BREAK SPACE}' * 4 * (self.level or 0) + self.name

    @classmethod
    def get_currency(cls, lines, name):
        pool = Pool()
        Company = pool.get('company.company')
        company = Transaction().context.get('company')
        currency = Company(company).currency.id if company else None
        return dict.fromkeys(map(int, lines), currency)

    @classmethod
    def get_amounts(cls, lines, names):
        result = {n: dict.fromkeys(map(int, lines)) for n in names}
        context = Transaction().context
        if not all(
                context.get(n) for n in ['company', 'from_date', 'to_date']):
            return result
        by_statement = defaultdict(list)
        for line in lines:
            by_statement[line.statement].append(line)
        for statement, lines in by_statement.items():
            amounts = StatementAmounts.from_context(statement)
            comparison = StatementAmounts.from_context(
                statement, comparison=True)
            for line in lines:
                if line.type == 'title':
                    continue
                values = {'amount': amounts.get(line)}
                values['percentage'] = amounts.percentage(line)
                if comparison:
                    values['amount_comparison'] = comparison.get(line)
                    values['difference'] = (
                        values['amount'] - values['amount_comparison'])
                for name in names:
                    result[name][line.id] = values.get(name)
        return result


class StatementLineAccount(ModelSQL):
    __name__ = 'account.mx.statement.line-account.account'
    __string__ = "Financial Statement Line - Account"

    line = fields.Many2One(
        'account.mx.statement.line', "Line", required=True,
        ondelete='CASCADE')
    account = fields.Many2One(
        'account.account', "Account", required=True, ondelete='CASCADE')


class StatementContext(ModelView):
    __name__ = 'account.mx.statement.context'
    __string__ = "Financial Statement Context"

    company = fields.Many2One('company.company', "Company", required=True)
    statement = fields.Many2One(
        'account.mx.statement', "Statement", required=True,
        domain=[
            ('company', 'in', [None, Eval('company', -1)]),
            ])
    from_date = fields.Date(
        "From Date", required=True,
        domain=[
            If(Eval('to_date') & Eval('from_date'),
                ('from_date', '<=', Eval('to_date')),
                ()),
            ])
    to_date = fields.Date(
        "To Date", required=True,
        domain=[
            If(Eval('from_date') & Eval('to_date'),
                ('to_date', '>=', Eval('from_date')),
                ()),
            ])
    posted = fields.Boolean(
        "Posted Move", help="Only include posted moves.")
    detail = fields.Boolean(
        "Detail Accounts", help="Print the accounts of each line.")
    comparison = fields.Boolean("Comparison")
    from_date_comparison = fields.Date(
        "From Date",
        domain=[
            If(Eval('to_date_comparison') & Eval('from_date_comparison'),
                ('from_date_comparison', '<=', Eval('to_date_comparison')),
                ()),
            ],
        states={
            'invisible': ~Eval('comparison', False),
            'required': Bool(Eval('comparison', False)),
            })
    to_date_comparison = fields.Date(
        "To Date",
        states={
            'invisible': ~Eval('comparison', False),
            'required': Bool(Eval('comparison', False)),
            })

    @classmethod
    def default_company(cls):
        return Transaction().context.get('company')

    @classmethod
    def default_statement(cls):
        pool = Pool()
        Statement = pool.get('account.mx.statement')
        context = Transaction().context
        if context.get('statement'):
            return context['statement']
        if context.get('statement_kind'):
            company = context.get('company')
            statements = Statement.search([
                    ('kind', '=', context['statement_kind']),
                    ('company', 'in', [None, company]),
                    ], order=[('id', 'ASC')])
            # Prefer the one customized for the company
            for statement in statements:
                if statement.company:
                    return statement.id
            if statements:
                return statements[0].id

    @classmethod
    def default_from_date(cls):
        context = Transaction().context
        if context.get('from_date'):
            return context['from_date']
        return fiscalyear_start(
            context.get('company'), Pool().get('ir.date').today())

    @classmethod
    def default_to_date(cls):
        context = Transaction().context
        return context.get('to_date') or Pool().get('ir.date').today()

    @classmethod
    def default_posted(cls):
        return Transaction().context.get('posted', True)

    @classmethod
    def default_detail(cls):
        return Transaction().context.get('detail', False)

    @classmethod
    def default_comparison(cls):
        return Transaction().context.get('comparison', False)

    @classmethod
    def default_from_date_comparison(cls):
        return Transaction().context.get('from_date_comparison')

    @classmethod
    def default_to_date_comparison(cls):
        return Transaction().context.get('to_date_comparison')

    @fields.depends('comparison', 'from_date', 'to_date')
    def on_change_comparison(self):
        self.from_date_comparison = self.to_date_comparison = None
        if self.comparison:
            year = relativedelta(years=1)
            if self.from_date:
                self.from_date_comparison = self.from_date - year
            if self.to_date:
                self.to_date_comparison = self.to_date - year


def fiscalyear_start(company, date):
    pool = Pool()
    FiscalYear = pool.get('account.fiscalyear')
    fiscalyears = FiscalYear.search([
            ('company', '=', company),
            ('start_date', '<=', date),
            ('end_date', '>=', date),
            ], limit=1)
    if fiscalyears:
        return fiscalyears[0].start_date
    return date.replace(month=1, day=1)


class Balances:
    """Debit and credit by account of a company for a period.

    The closing of the fiscal year is part of the balances but not of the
    movements of the period, which would otherwise have no result.
    """

    def __init__(self, company, from_date, to_date, posted=True):
        self.company = company
        self.from_date = from_date
        self.to_date = to_date
        self.posted = posted
        self._cache = {}

    def moves_domain(self, measure):
        "The domain on move lines for the measure"
        if measure == 'opening':
            domain = [('move.date', '<', self.from_date)]
        elif measure == 'closing':
            domain = [('move.date', '<=', self.to_date)]
        else:
            domain = [
                ('move.date', '>=', self.from_date),
                ('move.date', '<=', self.to_date),
                ('move.journal.type', '!=', 'situation'),
                ]
        domain.append(('move.company', '=', self.company))
        if self.posted:
            domain.append(('move.state', '=', 'posted'))
        return domain

    def _query(self, from_date=None, to_date=None, closing=True,
            counterpart=None):
        pool = Pool()
        line = pool.get('account.move.line').__table__()
        move = pool.get('account.move').__table__()
        journal = pool.get('account.journal').__table__()
        where = move.company == self.company
        if self.posted:
            where &= move.state == 'posted'
        if from_date:
            where &= move.date >= from_date
        if to_date:
            where &= move.date <= to_date
        if not closing:
            where &= journal.type != 'situation'
        if counterpart is not None:
            if not counterpart:
                return {}
            other = pool.get('account.move.line').__table__()
            where &= move.id.in_(
                other.select(
                    other.move, where=other.account.in_(list(counterpart))))
        query = (line
            .join(move, condition=line.move == move.id)
            .join(journal, condition=move.journal == journal.id)
            .select(
                line.account,
                Sum(line.debit).as_('debit'),
                Sum(line.credit).as_('credit'),
                where=where,
                group_by=line.account))
        if backend.name == 'sqlite':
            sqlite_apply_types(query, [None, 'NUMERIC', 'NUMERIC'])
        cursor = Transaction().connection.cursor()
        cursor.execute(*query)
        return {a: (d or ZERO, c or ZERO) for a, d, c in cursor}

    def period(self, closing=False, counterpart=None):
        "Return {account: (debit, credit)} of the moves of the period"
        return self._query(
            self.from_date, self.to_date, closing=closing,
            counterpart=counterpart)

    def get(self, measure, counterpart=None):
        "Return {account: (debit, credit)}"
        key = measure, counterpart
        if key not in self._cache:
            if measure == 'opening':
                values = self._query(
                    to_date=self.from_date - dt.timedelta(1))
            elif measure == 'closing':
                values = self._query(to_date=self.to_date)
            else:
                values = self.period(counterpart=counterpart)
            self._cache[key] = values
        return self._cache[key]

    def result(self, measure, part, accounts):
        "Return the debit less the credit of the income statement accounts"
        key = 'result', measure, part
        if key not in self._cache:
            if measure not in {'opening', 'closing'}:
                values = self.get('change') if part == 'year' else {}
            else:
                date = (
                    self.to_date if measure == 'closing'
                    else self.from_date - dt.timedelta(1))
                start = fiscalyear_start(self.company, date)
                if part == 'year':
                    values = self._query(start, date)
                else:
                    values = self._query(to_date=start - dt.timedelta(1))
            self._cache[key] = sum(
                (d - c for a, (d, c) in values.items() if a in accounts),
                ZERO)
        return self._cache[key]


class StatementAmounts:
    "Compute the amounts of the lines of a statement"

    def __init__(self, statement, balances):
        pool = Pool()
        Account = pool.get('account.account')
        self.statement = statement
        self.balances = balances
        self.lines = {
            line.code: line for line in statement.lines if line.code}
        with Transaction().set_context(active_test=False):
            accounts = Account.search([
                    ('company', '=', balances.company),
                    ('type', '!=', None),
                    ])
        self.accounts = {a.id: a for a in accounts}
        self._codes = {
            a.id: a.mx_codigo_agrupador.code for a in accounts
            if a.mx_codigo_agrupador}
        self._income = {
            a.id for a in accounts if a.type.statement == 'income'}
        self._explicit = {
            a.id for line in statement.lines for a in line.accounts}
        self._cache = {}

    @classmethod
    def from_context(cls, statement, comparison=False):
        context = Transaction().context
        suffix = ''
        if comparison:
            suffix = '_comparison'
            if not context.get('comparison'):
                return
        dates = [context.get(n + suffix) for n in ['from_date', 'to_date']]
        if not all(dates):
            return
        return cls(statement, Balances(
                context['company'], *dates,
                posted=context.get('posted', True)))

    def _select(self, codes):
        match = parse_codes(codes)
        return frozenset(a for a, c in self._codes.items() if match(c))

    def line_accounts(self, line, column=None):
        "Return the ids of the accounts of the line"
        own = {a.id for a in line.accounts} & self.accounts.keys()
        accounts = (self._select(line.codes) - self._explicit) | own
        if column and (column.codes or column.result):
            accounts &= self._select(column.codes)
        return accounts

    def _result_parts(self, line, column=None):
        parts = line.result_parts
        if column and (column.codes or column.result):
            parts = parts & column.result_parts
        return parts

    def by_account(self, line, column=None):
        "Return {account: amount}"
        counterpart = None
        measure = line.measure
        if line.counterpart_codes and measure not in {'opening', 'closing'}:
            counterpart = self._select(line.counterpart_codes)
        values = self.balances.get(
            measure if measure in {'opening', 'closing'} else 'change',
            counterpart)
        amounts = {}
        for account in self.line_accounts(line, column):
            debit, credit = values.get(account, (ZERO, ZERO))
            if measure == 'debit':
                amount = debit
            elif measure == 'credit':
                amount = credit
            else:
                amount = debit - credit
                if line.sign == 'credit':
                    amount = -amount
            if amount:
                amounts[account] = amount
        return amounts

    def get(self, line, column=None, _path=()):
        key = line.id, column.id if column else None
        if key in self._cache:
            return self._cache[key]
        if line.id in _path:
            raise StatementError(gettext(
                    'account_mx_reports.msg_statement_formula_recursion',
                    line=line.rec_name))
        amount = ZERO
        if line.type == 'accounts':
            amount = sum(self.by_account(line, column).values(), ZERO)
            for part in self._result_parts(line, column):
                result = self.balances.result(
                    line.measure, part, self._income)
                amount += -result if line.sign == 'credit' else result
        elif line.type == 'formula':
            for sign, code in parse_formula(line.formula):
                if code not in self.lines:
                    raise StatementError(gettext(
                            'account_mx_reports.msg_statement_formula_code',
                            line=line.rec_name, code=code))
                amount += sign * self.get(
                    self.lines[code], column, _path + (line.id,))
        self._cache[key] = amount
        return amount

    def percentage(self, line):
        base = self.lines.get(self.statement.percentage_code)
        if not base or line.type == 'title':
            return None
        base = self.get(base)
        if not base:
            return None
        return (self.get(line) / base).quantize(Decimal('0.0001'))


class OpenStatementLine(Wizard):
    __name__ = 'account.mx.statement.line.open'
    start_state = 'open_'
    open_ = StateAction('account.act_move_line_form')

    def do_open_(self, action):
        line = self.record
        domain = [('id', '=', -1)]
        amounts = StatementAmounts.from_context(line.statement)
        if line.type == 'accounts' and amounts:
            accounts = set(amounts.line_accounts(line))
            if line.result:
                accounts |= amounts._income
            domain = amounts.balances.moves_domain(line.measure)
            domain.append(('account', 'in', sorted(accounts)))
            if (line.counterpart_codes
                    and line.measure not in {'opening', 'closing'}):
                domain.append(('move.lines.account', 'in', sorted(
                            amounts._select(line.counterpart_codes))))
        action['name'] = '%s (%s)' % (action['name'], line.name)
        action['pyson_domain'] = PYSONEncoder().encode(domain)
        return action, {}


class PeriodReport(Report):
    "Base of the reports named after their title and closing date"

    @classmethod
    def get_title(cls):
        raise NotImplementedError

    @classmethod
    def execute(cls, ids, data):
        type_, content, direct_print, name = super().execute(ids, data)
        title, date = cls.get_title(), Transaction().context.get('to_date')
        if title and date:
            name = '%s %s' % (title, date)
        return type_, content, direct_print, name


class StatementReport(PeriodReport):
    __name__ = 'account.mx.statement'

    @classmethod
    def get_title(cls):
        Statement = Pool().get('account.mx.statement')
        statement = Transaction().context.get('statement')
        return Statement(statement).name if statement else None

    @classmethod
    def get_context(cls, records, header, data):
        pool = Pool()
        Company = pool.get('company.company')
        Statement = pool.get('account.mx.statement')
        context = super().get_context(records, header, data)
        t_context = Transaction().context
        if not t_context.get('statement'):
            raise StatementError(
                gettext('account_mx_reports.msg_statement_missing'))
        statement = Statement(t_context['statement'])
        company = Company(t_context['company'])
        amounts = StatementAmounts.from_context(statement)
        comparison = StatementAmounts.from_context(statement, comparison=True)
        context['statement'] = statement
        context['company'] = company
        context['subtitle'] = cls.period_name(
            statement, t_context['from_date'], t_context['to_date'])
        context['currency_name'] = gettext(
            'account_mx_reports.msg_statement_currency',
            currency=company.currency.name)
        context['headers'], context['rows'] = cls.table(
            statement, amounts, comparison, t_context)
        context['number'] = lambda value: (
            '' if value is None else cls.format_number(
                value, None, digits=company.currency.digits))
        context['percent'] = lambda value: (
            '' if value is None else cls.format_number(
                value * 100, None, digits=1) + ' %')
        context['prepared_by'] = gettext(
            'account_mx_reports.msg_statement_prepared_by')
        context['authorized_by'] = gettext(
            'account_mx_reports.msg_statement_authorized_by')
        return context

    @classmethod
    def period_name(cls, statement, from_date, to_date):
        if statement.at_date:
            return gettext(
                'account_mx_reports.msg_statement_at_date',
                date=cls.format_date(to_date))
        return gettext(
            'account_mx_reports.msg_statement_period',
            from_date=cls.format_date(from_date),
            to_date=cls.format_date(to_date))

    @classmethod
    def table(cls, statement, amounts, comparison, context):
        """Return the headers and the rows.

        Headers are (name, type) and rows (line, name, level, values), where
        line is None for the detail of an account.
        """
        columns = list(statement.columns) if statement.columns else [None]
        base = statement.percentage_code
        single = columns == [None]

        def dates(suffix=''):
            to_date = cls.format_date(context['to_date' + suffix])
            if statement.at_date:
                return to_date
            return '%s - %s' % (
                cls.format_date(context['from_date' + suffix]), to_date)

        if single:
            headers = [(dates(), 'amount')]
            if base:
                headers.append(('%', 'percent'))
            if comparison:
                headers.append((dates('_comparison'), 'amount'))
                if base:
                    headers.append(('%', 'percent'))
                headers.append((gettext(
                            'account_mx_reports.msg_statement_difference'),
                        'amount'))
        else:
            headers = [(column.name, 'amount') for column in columns]

        rows = []
        for line in statement.lines:
            if line.show == 'never':
                continue
            if line.type == 'title':
                rows.append((line, line.name, line.level, []))
                continue
            details = {}
            if single:
                values = [amounts.get(line)]
                if base:
                    values.append(amounts.percentage(line))
                if comparison:
                    values.append(comparison.get(line))
                    if base:
                        values.append(comparison.percentage(line))
                    values.append(amounts.get(line) - comparison.get(line))
            else:
                values = [amounts.get(line, column) for column in columns]
            if line.show == 'not_zero' and not any(values):
                continue
            rows.append((line, line.name, line.level, values))
            if context.get('detail') and line.type == 'accounts':
                if single:
                    now = amounts.by_account(line)
                    then = comparison.by_account(line) if comparison else {}
                    for account in now.keys() | then.keys():
                        a, b = now.get(account, ZERO), then.get(account, ZERO)
                        detail = [a]
                        if base:
                            detail.append(None)
                        if comparison:
                            detail.append(b)
                            if base:
                                detail.append(None)
                            detail.append(a - b)
                        details[account] = detail
                else:
                    by_column = [
                        amounts.by_account(line, c) for c in columns]
                    for account in set().union(*by_column):
                        details[account] = [
                            v.get(account, ZERO) for v in by_column]
                for account in sorted(
                        details,
                        key=lambda a: amounts.accounts[a].code or ''):
                    rows.append((
                            None, amounts.accounts[account].rec_name,
                            line.level + 1, details[account]))
        return headers, rows


class XLSXReport(Report):
    "Base of the reports to a spreadsheet"

    @classmethod
    def _execute(cls, records, header, data, action):
        workbook = Workbook()
        cls.fill(workbook.active, cls.get_context(records, header, data))
        output = io.BytesIO()
        workbook.save(output)
        return 'xlsx', output.getvalue()

    @classmethod
    def write_titles(cls, sheet, context, title):
        for value in [
                context['company'].party.name, title, context['subtitle'],
                context['currency_name']]:
            sheet.append([value])
        for row in [1, 2]:
            sheet.cell(row, 1).font = Font(bold=True, size=13)
        sheet.append([])

    @classmethod
    def write_headers(cls, sheet, headers):
        sheet.append(headers)
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True)
            cell.border = Border(bottom=Side('thin'))
            cell.alignment = Alignment(
                horizontal='right' if cell.column > 1 else None,
                wrap_text=True)
        # Getting the cell would add an empty row
        sheet.freeze_panes = 'A%s' % (sheet.max_row + 1)

    @classmethod
    def number_format(cls, currency):
        digits = '.' + '0' * currency.digits if currency.digits else ''
        return '#,##0%s;-#,##0%s' % (digits, digits)


class StatementXLSX(XLSXReport, StatementReport):
    __name__ = 'account.mx.statement.xlsx'

    @classmethod
    def fill(cls, sheet, context):
        cls.write_titles(sheet, context, context['statement'].name)
        headers = context['headers']
        cls.write_headers(sheet, [None] + [name for name, _ in headers])
        number_format = cls.number_format(context['company'].currency)
        for line, name, level, values in context['rows']:
            sheet.append([name] + values)
            row = sheet[sheet.max_row]
            row[0].alignment = Alignment(indent=level)
            for cell, (_, type_) in zip(row[1:], headers):
                cell.number_format = (
                    '0.0%' if type_ == 'percent' else number_format)
            if line and (line.total or line.type == 'title'):
                for cell in row:
                    cell.font = Font(bold=True)
                    if line.total and cell.column > 1:
                        cell.border = Border(top=Side('thin'))
        sheet.column_dimensions['A'].width = 55
        for i in range(len(headers)):
            sheet.column_dimensions[get_column_letter(i + 2)].width = 19
