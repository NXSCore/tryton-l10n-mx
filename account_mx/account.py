# This file is part of account_mx.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction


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
                # Utilidad y pérdida cambiaria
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
