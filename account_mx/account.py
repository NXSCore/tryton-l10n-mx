# This file is part of account_mx.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.model import fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval
from trytond.transaction import Transaction


class TaxTemplate(metaclass=PoolMeta):
    __name__ = 'account.tax.template'
    mx_cash_account = fields.Many2One(
        'account.account.template', "Account when Paid")
    mx_archived = fields.Boolean(
        "Create Archived",
        help="The tax is created inactive; each company activates those it "
            "uses.")

    def _get_tax_value(self, tax=None):
        values = super()._get_tax_value(tax=tax)
        if tax:
            # Each company chooses its active taxes
            values.pop('active', None)
        elif self.mx_archived:
            values['active'] = False
        return values

    @classmethod
    def create_tax(
            cls, account_id, company_id, template2account, template2tax=None):
        pool = Pool()
        Tax = pool.get('account.tax')
        if template2tax is None:
            template2tax = {}
        super().create_tax(
            account_id, company_id, template2account,
            template2tax=template2tax)
        Tax._mx_update_cash_account(template2account, template2tax)


class Tax(metaclass=PoolMeta):
    __name__ = 'account.tax'
    mx_cash_account = fields.Many2One(
        'account.account', "Account when Paid",
        domain=[
            ('company', '=', Eval('company', -1)),
            ('type', '!=', None),
            ('closed', '!=', True),
            ],
        help="When the invoice is paid, the tax is transferred to this "
        "account. Leave empty to neither transfer nor report it.")

    @classmethod
    def update_tax(cls, company_id, template2account, template2tax=None):
        if template2tax is None:
            template2tax = {}
        super().update_tax(
            company_id, template2account, template2tax=template2tax)
        cls._mx_update_cash_account(template2account, template2tax)

    @classmethod
    def _mx_update_cash_account(cls, template2account, template2tax):
        pool = Pool()
        Template = pool.get('account.tax.template')
        taxes = []
        for template, tax in zip(
                Template.browse(template2tax.keys()),
                cls.browse(template2tax.values())):
            if tax.template_override:
                continue
            account = (
                template2account.get(template.mx_cash_account.id)
                if template.mx_cash_account else None)
            if account != (
                    tax.mx_cash_account.id if tax.mx_cash_account else None):
                tax.mx_cash_account = account
                taxes.append(tax)
        cls.save(taxes)


class Journal(metaclass=PoolMeta):
    __name__ = 'account.journal'

    @classmethod
    def check_modification(cls, mode, journals, values=None, external=False):
        # When a new dependency is activated, the journal of the taxes is
        # written again with its same type, but it already has moves
        if (mode == 'write' and 'type' in values
                and all(j.type == values['type'] for j in journals)):
            values = {k: v for k, v in values.items() if k != 'type'}
        super().check_modification(
            mode, journals, values=values, external=external)


class CreateChart(metaclass=PoolMeta):
    __name__ = 'account.create_chart'

    @property
    def _is_mx_chart(self):
        ModelData = Pool().get('ir.model.data')
        return (self.account.account_template.id
            == ModelData.get_id('account_mx', 'plan_sat'))

    def default_properties(self, fields):
        defaults = super().default_properties(fields)
        if self._is_mx_chart:
            for name, account in [
                    ('account_receivable', 'cuenta_105_01'),
                    ('account_payable', 'cuenta_201_01'),
                    ('category_account_expense', 'cuenta_502_01'),
                    ('category_account_revenue', 'cuenta_401_01'),
                    ]:
                defaults[name] = self.get_account('account_mx.' + account)
        return defaults

    def transition_create_properties(self):
        Configuration = Pool().get('account.configuration')
        state = super().transition_create_properties()
        if self._is_mx_chart:
            with Transaction().set_context(
                    company=self.properties.company.id):
                config = Configuration(1)
                # Currency exchange gain and loss
                for name, account in [
                        ('credit', 'cuenta_702_01'),
                        ('debit', 'cuenta_701_01'),
                        ]:
                    name = 'currency_exchange_%s_account' % name
                    if not getattr(config, name):
                        setattr(config, name,
                            self.get_account('account_mx.' + account))
                config.save()
        return state
