# This file is part of account_mx.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import re
from decimal import Decimal
from unittest import TestCase

from trytond.modules.account.tests import create_chart
from trytond.modules.account_mx import diot_txt
from trytond.modules.account_mx_electronic.account import naturaleza
from trytond.modules.company.tests import (
    CompanyTestMixin, create_company, set_company)
from trytond.pool import Pool
from trytond.tests.test_tryton import ModuleTestCase, with_transaction


class AccountMxTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account MX module"
    module = 'account_mx'

    @with_transaction()
    def test_template(self):
        "Test the chart has all the grouping codes that a company uses"
        pool = Pool()
        Code = pool.get('mx.sat.codigo_agrupador')
        Template = pool.get('account.account.template')
        ModelData = pool.get('ir.model.data')
        root = ModelData.get_id('account_mx', 'plan_sat')
        templates = Template.search([('parent', 'child_of', [root])])
        # Those of third level are additional details
        by_code = {
            t.code[:-4].removesuffix('.00'): t
            for t in templates if t.code and t.code.endswith('.000')}
        detail = [
            t for t in templates if t.code and not t.code.endswith('.000')]
        self.assertEqual(
            [t.code for t in templates
                if t.code
                and not re.fullmatch(r'\d{3}\.\d{2}\.\d{3}', t.code)],
            [])
        for template in detail:
            self.assertEqual(
                template.mx_codigo_agrupador,
                template.parent.mx_codigo_agrupador)
        codes = {c.code: c.name for c in Code.search([])}

        self.assertEqual(
            len(by_code), len(templates) - len(detail) - 1)
        self.assertEqual(set(codes) - set(by_code), {'000'})
        self.assertEqual(set(by_code) - set(codes), set())
        for code, template in by_code.items():
            with self.subTest(code=code):
                self.assertEqual(template.name, codes[code])
                if template.mx_codigo_agrupador:
                    self.assertEqual(template.mx_codigo_agrupador.code, code)
                # Only the subaccounts have moves
                self.assertEqual(
                    bool(template.type),
                    all(c in detail for c in template.childs))
                if template.type:
                    self.assertTrue(template.mx_codigo_agrupador)
                    self.assertFalse(template.type.childs)
                    self.assertEqual(template.type.statement, {
                            '1': 'balance', '2': 'balance', '3': 'balance',
                            '8': 'off-balance'}.get(code[0], 'income'))
                    self.assertEqual(
                        bool(template.type.assets), code[0] == '1')

    @with_transaction()
    def test_create_chart(self):
        "Test create and update the chart of a company"
        pool = Pool()
        Account = pool.get('account.account')
        Tax = pool.get('account.tax')
        TaxCode = pool.get('account.tax.code')
        TaxRule = pool.get('account.tax.rule')
        Code = pool.get('mx.sat.code')
        Configuration = pool.get('account.configuration')
        UpdateChart = pool.get('account.update_chart', type='wizard')
        company = create_company()
        with set_company(company):
            create_chart(company, chart='account_mx.plan_sat')

            config = Configuration(1)
            self.assertEqual(
                config.default_account_receivable.code, '105.01.000')
            self.assertEqual(config.default_account_payable.code, '201.01.000')
            self.assertEqual(
                config.default_category_account_revenue.code, '401.01.000')
            self.assertEqual(
                config.default_category_account_expense.code, '502.01.000')
            self.assertEqual(
                config.currency_exchange_debit_account.code, '701.01.000')
            bank, = Account.search([('code', '=', '102.01.000')])
            self.assertEqual(bank.mx_codigo_agrupador.code, '102.01')
            self.assertEqual(bank.name, 'Bancos nacionales')
            fees, = Account.search([('code', '=', '603.34.000')])
            self.assertEqual(
                sorted(t.rate for t in fees.taxes),
                sorted(t.rate for t in Tax.search([
                            ('name', 'in', [
                                    'IVA 16% compras',
                                    'Retención ISR 10% honorarios',
                                    'Retención IVA 2/3 a proveedores',
                                    ])])))
            self.assertEqual(TaxRule.search([], count=True), 5)
            self.assertTrue(TaxCode.search([]))
            count = Account.search([], count=True)

            # Without the SAT catalogs the taxes have no code; it is completed
            # when the chart is updated
            taxes = Tax.search([('active', 'in', [True, False])])
            self.assertEqual(len(taxes), 150)
            self.assertEqual(len([t for t in taxes if t.active]), 22)
            for tax in taxes:
                if tax.childs:
                    # It only groups the taxes of the imported services
                    self.assertEqual(tax.type, 'none')
                    self.assertEqual(sum(t.rate for t in tax.childs), 0)
                    continue
                self.assertEqual(
                    tax.mx_cash_account.template,
                    tax.template.mx_cash_account)
            ish, = [t for t in taxes if t.name == 'ISH Jalisco 5% ventas']
            self.assertTrue(ish.mx_local)
            ish.active = True
            ish.save()
            vat, = Tax.search([('name', '=', 'IVA 8% compras '
                        '(región fronteriza)')])
            vat.active = False
            vat.save()
            self.assertEqual({t.mx_impuesto for t in taxes}, {None})
            self.assertEqual(
                {t.mx_tipo_factor for t in taxes},
                {'Tasa', 'Cuota', 'Exento'})
            Code.create([{
                        'catalog': 'c_Impuesto', 'code': c, 'name': n}
                    for c, n in [
                        ('001', 'ISR'), ('002', 'IVA'), ('003', 'IEPS')]])
            session_id, _, _ = UpdateChart.create()
            update = UpdateChart(session_id)
            update.start.account, = Account.search([('parent', '=', None)])
            update.transition_update()
            taxes = Tax.search([('active', 'in', [True, False])])
            self.assertEqual(len(taxes), 150)
            for tax in taxes:
                code = tax.template.mx_impuesto
                if code == 'local':
                    self.assertTrue(tax.mx_local)
                else:
                    self.assertEqual(tax.mx_impuesto.code, code)
            # The update keeps the taxes activated by the company
            self.assertTrue(Tax(ish.id).active)
            self.assertFalse(Tax(vat.id).active)
            self.assertEqual(Account.search([], count=True), count)

    def test_naturaleza_orden(self):
        "Test the contra account of the memorandum accounts is credit"
        self.assertEqual(naturaleza('801.01'), 'D')
        self.assertEqual(naturaleza('801.02'), 'A')
        self.assertEqual(naturaleza('899.02'), 'A')


class DiotTestCase(TestCase):
    "Test the batch file of the DIOT"

    def test_line(self):
        "Test the position of each field, as on the example of the SAT"
        # The example has 1000 and 10 for the value and the returns, 10 for
        # the creditable VAT, 1 for the not creditable and 100 for the others
        row = diot_txt.Renglon(
            tipo_tercero='05', operacion='02', id_fiscal='IDFISCAL',
            nombre='Nombre ext', pais='ZZZ', lugar='Especificar')
        for name in diot_txt.GRAVADOS:
            row.valor[name] = Decimal(1000)
            row.devoluciones[name] = Decimal(10)
            row.iva[name, 'gravadas'] = Decimal(10)
            row.iva[name, 'proporcion'] = Decimal(11)
            for treatment in ['requisitos', 'exentas', 'no_objeto']:
                row.iva[name, treatment] = Decimal(1)
        for name in diot_txt.OTROS:
            row.otros[name] = Decimal(100)
        self.assertEqual(row.cerrar(Decimal('0.9')), 0)
        self.assertEqual(
            row.linea(),
            '05|02||IDFISCAL|Nombre ext|ZZZ|Especificar|'
            + '1000|10|' * 5 + '10|' * 10 + '1|' * 20 + '100|' * 6 + '01')

    def test_national(self):
        "Test a national supplier has no foreign data nor zeros"
        row = diot_txt.Renglon(
            tipo_tercero='04', operacion='85', rfc='AAA010101AAA',
            nombre='Nombre')
        row.valor['iva16'] = Decimal('1000.50')
        row.iva['iva16', 'gravadas'] = Decimal('160.08')
        row.cerrar()
        fields = row.linea().split('|')
        self.assertEqual(len(fields), 54)
        self.assertEqual(
            {i: f for i, f in enumerate(fields, 1) if f}, {
                1: '04', 2: '85', 3: 'AAA010101AAA',
                12: '1001', 22: '160', 54: '01'})

    def test_excess(self):
        "Test the returns do not exceed the value"
        row = diot_txt.Renglon(tipo_tercero='04', operacion='85')
        row.valor['iva16'] = Decimal(100)
        row.devoluciones['iva16'] = Decimal(150)
        row.iva['iva16', 'gravadas'] = Decimal(-8)
        self.assertEqual(row.cerrar(), 50)
        self.assertEqual(row.valor['iva16'], 100)
        self.assertEqual(row.devoluciones['iva16'], 100)
        self.assertEqual(row.acreditable['iva16', 'gravadas'], 0)

    def test_removed_payment(self):
        "Test a payment of a previous month that was removed"
        row = diot_txt.Renglon(tipo_tercero='04', operacion='85')
        row.valor['iva16'] = Decimal(-100)
        self.assertEqual(row.cerrar(), 100)
        self.assertFalse(any(row.importes))

    def test_text(self):
        "Test the separator is removed from the texts"
        self.assertEqual(diot_txt.texto('A|B\n C', 40), 'A B C')
        self.assertEqual(diot_txt.texto('ABCDEF', 3), 'ABC')
        self.assertIn('USA', diot_txt.PAISES)


del ModuleTestCase
