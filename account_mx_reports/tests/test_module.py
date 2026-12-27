# This file is part of account_mx_reports.  The COPYRIGHT file at the top
# level of this repository contains the full copyright notices and license
# terms.
import datetime as dt
import unittest
from decimal import Decimal

from trytond.modules.account_mx_reports.aged_balance import age
from trytond.modules.account_mx_reports.statement import (
    parse_codes, parse_formula)
from trytond.modules.company.tests import CompanyTestMixin
from trytond.pool import Pool
from trytond.tests.test_tryton import ModuleTestCase, with_transaction


class ParseTestCase(unittest.TestCase):
    "Test the SAT codes and the formulas"

    def test_codes(self):
        match = parse_codes('101-103, 105 201.01, !105.02')
        for code in ['101', '101.02', '103.99', '105.01', '201.01']:
            self.assertTrue(match(code), code)
        for code in ['100', '104', '105.02', '201', '201.02']:
            self.assertFalse(match(code), code)
        match = parse_codes('601.12-601.45')
        self.assertTrue(match('601.45'))
        self.assertFalse(match('601.46'))
        self.assertFalse(match('601'))
        self.assertFalse(parse_codes(None)('101'))
        for codes in ['10', '101-', 'abc', '101.1']:
            with self.assertRaises(ValueError):
                parse_codes(codes)

    def test_formula(self):
        self.assertEqual(
            parse_formula('- A + B2-C'), [(-1, 'A'), (1, 'B2'), (-1, 'C')])
        for formula in ['', None, 'A B', 'A + ', 'A * B', '1 + A']:
            with self.assertRaises(ValueError):
                parse_formula(formula)


class AgeTestCase(unittest.TestCase):
    "Test the terms of the aged balance"

    def test_age(self):
        date = dt.date(2026, 6, 30)

        def lines(*values):
            return [
                (date - dt.timedelta(days), Decimal(amount))
                for days, amount in values]

        for values, oldest, terms in [
                ([], None, [0, 0, 0, 0, 0]),
                ([(-5, 10), (0, 10)], 0, [20, 0, 0, 0, 0]),
                ([(1, 1), (30, 2), (31, 4), (60, 8), (61, 16), (90, 32),
                        (91, 64)], 91, [0, 3, 12, 48, 64]),
                # The payment settles the oldest whatever its date
                ([(10, 100), (40, 100), (0, -150)], 10, [0, 50, 0, 0, 0]),
                ([(40, 100), (0, -150)], None, [-50, 0, 0, 0, 0]),
                ]:
            with self.subTest(values=values):
                due, result = age(lines(*values), date)
                self.assertEqual(result, terms)
                self.assertEqual(
                    due,
                    None if oldest is None else date - dt.timedelta(oldest))


class AccountMxReportsTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account Mx Reports module"
    module = 'account_mx_reports'
    # The default statements are shared by the companies
    _skip_company_rule = {('account.mx.statement', 'company')}

    @with_transaction()
    def test_statements_complete(self):
        "Test each SAT code is once in the default statements"
        pool = Pool()
        SATCode = pool.get('mx.sat.codigo_agrupador')
        Statement = pool.get('account.mx.statement')
        codes = [
            c.code for c in SATCode.search([])
            if len(c.code) == 6 and c.code[0] in '1234567'
            and c.code[1:3] != '00']
        balance = [c for c in codes if c[0] in '123']
        cash = {'101', '102', '103'}
        expected = {
            'position': balance,
            'income': [c for c in codes if c[0] in '4567'],
            'cash_flow': [c for c in balance if c[:3] not in cash],
            }
        for kind, codes in expected.items():
            statement, = Statement.search([('kind', '=', kind)])
            matches = [
                parse_codes(line.codes) for line in statement.lines
                if line.type == 'accounts' and line.codes
                and not (kind == 'cash_flow' and (
                        line.measure != 'change' or line.code == 'TAX'))
                and line.code != 'OCI' or (
                    kind == 'position' and line.code == 'OCI')]
            for code in codes:
                with self.subTest(kind=kind, code=code):
                    self.assertEqual(sum(m(code) for m in matches), 1)

    @with_transaction()
    def test_statements_formulas(self):
        "Test the formulas of the default statements"
        pool = Pool()
        Statement = pool.get('account.mx.statement')
        statements = Statement.search([])
        self.assertEqual(
            {s.kind for s in statements},
            {'position', 'income', 'equity', 'cash_flow'})
        for statement in statements:
            codes = {line.code for line in statement.lines if line.code}
            for line in statement.lines:
                if line.type == 'formula':
                    self.assertLessEqual(
                        {c for _, c in parse_formula(line.formula)}, codes)


del ModuleTestCase
