# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Global invoice: one CFDI for the sales to the general public of a period.

The invoices keep their own accounting and wait without CFDI until a global
invoice, created with a wizard, reports them.
"""
import datetime as dt
from calendar import monthrange
from collections import defaultdict
from decimal import Decimal

from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool
from trytond.pyson import Eval, PYSONEncoder
from trytond.transaction import Transaction
from trytond.wizard import Button, StateAction, StateView, Wizard

from . import cfdi
from .catalogs import CFDI_STATE, MOTIVO_CANCELACION
from .comprobante import ComprobanteMixin
from .exceptions import CFDIError

# States in which the voucher exists, or may exist, for the SAT
ACTIVE = ['to_stamp', 'stamped', 'cancel_pending']
CLOSED = [*ACTIVE, 'cancelled']


def get_period(periodicidad, date):
    """Start and end of the period that includes the date.

    The weeks are cut at the end of the month because the CFDI is for only one
    month.
    """
    first = date.replace(day=1)
    last = date.replace(day=monthrange(date.year, date.month)[1])
    if periodicidad == '01':  # Daily
        return date, date
    elif periodicidad == '02':  # Weekly, from Monday
        monday = date - dt.timedelta(days=date.weekday())
        return max(monday, first), min(monday + dt.timedelta(days=6), last)
    elif periodicidad == '03':  # Fortnightly
        if date.day <= 15:
            return first, date.replace(day=15)
        return date.replace(day=16), last
    elif periodicidad == '05':  # Bimonthly
        if date.month % 2:
            end = date.replace(month=date.month + 1, day=1)
            return first, end.replace(
                day=monthrange(end.year, end.month)[1])
        return first.replace(month=date.month - 1), last
    return first, last


def informacion_global(periodicidad, date):
    "Values of the InformacionGlobal node"
    if periodicidad == '05':  # Bimonthly: codes 13 to 18
        meses = 12 + (date.month + 1) // 2
    else:
        meses = date.month
    return {
        'global_periodicidad': periodicidad,
        'global_meses': '%02d' % meses,
        'global_anio': date.year,
        }


class Global(ComprobanteMixin, ModelSQL, ModelView):
    __name__ = 'mx.cfdi.global'
    __string__ = "Global Invoice"

    _states = {
        'readonly': Eval('mx_cfdi_state').in_(CLOSED),
        }
    company = fields.Many2One(
        'company.company', "Company", required=True, readonly=True)
    currency = fields.Many2One(
        'currency.currency', "Currency", required=True, readonly=True)
    periodicidad = fields.Many2One(
        'mx.sat.code', "Periodicity", ondelete='RESTRICT', required=True,
        readonly=True, domain=[('catalog', '=', 'c_Periodicidad')])
    start_date = fields.Date("Start Date", required=True, readonly=True)
    end_date = fields.Date("End Date", required=True, readonly=True)
    forma_pago = fields.Many2One(
        'mx.sat.code', "Payment Form", ondelete='RESTRICT', states=_states,
        domain=[
            ('catalog', '=', 'c_FormaPago'),
            ('code', '!=', '99'),
            ],
        help="That of the sale with the greatest amount.")
    sustituye = fields.Many2One(
        'mx.cfdi.global', "Replaces", ondelete='RESTRICT', states=_states,
        domain=[
            ('company', '=', Eval('company', -1)),
            ('mx_cfdi_state', '=', 'cancelled'),
            ],
        help="The cancelled global invoice that this one replaces.")
    invoices = fields.One2Many(
        'account.invoice', 'mx_global', "Sales", states=_states,
        domain=[
            ('company', '=', Eval('company', -1)),
            ('currency', '=', Eval('currency', -1)),
            ('mx_cfdi_state', '=', 'to_global'),
            ],
        help="The sales to the general public and their returns.")
    amount = fields.Function(Monetary(
            "Amount", currency='currency', digits='currency'), 'get_amount')
    del _states

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [('end_date', 'DESC'), ('id', 'DESC')]
        cls.mx_cfdi_state.selection = [
            (None, "Draft") if key is None else (key, name)
            for key, name in CFDI_STATE if key != 'to_global']
        # 01 requires the replacement before the cancellation, but the sales
        # can not be on two global invoices at the same time
        cls.mx_cancel_motivo.selection = [
            (key, name) for key, name in MOTIVO_CANCELACION if key != '01']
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

    @property
    def is_open(self):
        "Whether its sales can still change"
        return self.mx_cfdi_state not in CLOSED

    @property
    def number(self):
        return 'G%s' % self.id

    def get_rec_name(self, name):
        return self.number

    @classmethod
    def search_rec_name(cls, name, clause):
        _, operator, operand, *extra = clause
        if operator.startswith('!') or operator.startswith('not '):
            bool_op = 'AND'
        else:
            bool_op = 'OR'
        domain = [bool_op, ('mx_cfdi_uuid', *clause[1:])]
        if isinstance(operand, str):
            code = operand.strip('%').upper().removeprefix('G')
            if code.isdigit():
                domain.append((
                        'id', '!=' if bool_op == 'AND' else '=', int(code)))
        return domain

    def get_amount(self, name):
        if self.mx_cfdi_xml:
            # The sales are released when it is cancelled
            return Decimal(
                cfdi.parse(bytes(self.mx_cfdi_xml)).get('Total'))
        return sum((i.total_amount for i in self.invoices), Decimal(0))

    # -----------------------------------------------------------------
    # Sales
    # -----------------------------------------------------------------
    @classmethod
    def pending_domain(cls, company):
        return [
            ('company', '=', company.id),
            ('type', '=', 'out'),
            ('state', 'in', ['posted', 'paid']),
            ('mx_cfdi_state', '=', 'to_global'),
            ('mx_global', '=', None),
            ]

    @classmethod
    def create_for_period(cls, company, periodicidad, start_date, end_date):
        "Create a draft for each currency with the sales of the period"
        pool = Pool()
        Invoice = pool.get('account.invoice')
        # The user may not have access to modify the posted invoices
        with Transaction().set_context(_check_access=False):
            invoices = Invoice.search([
                    cls.pending_domain(company),
                    ('invoice_date', '>=', start_date),
                    ('invoice_date', '<=', end_date),
                    ])
            Invoice.lock(invoices)
            groups = defaultdict(list)
            for invoice in Invoice.browse(invoices):
                if invoice.total_amount >= 0 and not invoice.mx_global:
                    groups[invoice.currency].append(invoice)
            globales = []
            for currency, sales in groups.items():
                greatest = max(sales, key=lambda i: i.total_amount)
                forma_pago = greatest.mx_forma_pago
                if forma_pago and forma_pago.code == '99':
                    forma_pago = None
                globales.append(cls(
                        company=company, currency=currency,
                        periodicidad=periodicidad, start_date=start_date,
                        end_date=end_date, forma_pago=forma_pago,
                        sustituye=cls._find_replaced(
                            company, currency, start_date, end_date)))
            cls.save(globales)
            for globale, sales in zip(globales, groups.values()):
                Invoice.write(sales, {'mx_global': globale.id})
            globales = cls.browse(globales)
            for globale in globales:
                globale._update_credits()
        return globales

    @classmethod
    def _find_replaced(cls, company, currency, start_date, end_date):
        "The cancelled global invoice of the period without replacement"
        cancelled = cls.search([
                ('company', '=', company.id),
                ('currency', '=', currency.id),
                ('start_date', '=', start_date),
                ('end_date', '=', end_date),
                ('mx_cfdi_state', '=', 'cancelled'),
                ])
        replaced = {g.sustituye for g in cls.search([
                    ('sustituye', 'in', [g.id for g in cancelled]),
                    ])}
        for globale in cancelled:
            if globale not in replaced:
                return globale

    def _update_credits(self):
        "Include the returns of the sales, and only those"
        pool = Pool()
        Invoice = pool.get('account.invoice')
        sales = {i for i in self.invoices if i.total_amount >= 0}
        credits = {i for i in self.invoices if i.total_amount < 0}
        pending = Invoice.search([
                self.pending_domain(self.company),
                ('lines.origin.invoice.mx_global', '=', self.id,
                    'account.invoice.line'),
                ])
        for credit in credits | set(pending):
            origins = credit._mx_origin_invoices()
            included = bool(origins) and all(i in sales for i in origins)
            if included != (credit in credits):
                Invoice.write([credit], {
                        'mx_global': self.id if included else None,
                        })

    @classmethod
    def check_modification(cls, mode, globales, values=None, external=False):
        super().check_modification(
            mode, globales, values=values, external=external)
        if mode == 'delete':
            for globale in globales:
                if not globale.is_open:
                    raise AccessError(gettext(
                            'account_invoice_mx_cfdi.msg_global_delete',
                            globale=globale.rec_name))

    @classmethod
    def copy(cls, globales, default=None):
        if globales:
            raise AccessError(gettext(
                    'account_invoice_mx_cfdi.msg_global_copy'))
        return super().copy(globales, default=default)

    # -----------------------------------------------------------------
    # Comprobante
    # -----------------------------------------------------------------
    def mx_get_comprobante(self):
        pool = Pool()
        SATCode = pool.get('mx.sat.code')
        company = self.company
        if not company.party.mx_rfc:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_emisor_rfc',
                    company=company.rec_name))
        if not self.forma_pago:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pago_forma',
                    pago=self.rec_name))
        now = self._mx_now()
        if self.start_date > now.date():
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_global_future',
                    globale=self.rec_name))
        periodicidad = self.periodicidad.code
        if periodicidad == '05' and company.mx_regimen_fiscal.code != '621':
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_global_bimestral',
                    globale=self.rec_name))
        sales = sorted(
            (i for i in self.invoices if i.total_amount >= 0),
            key=lambda i: (i.invoice_date, i.id))
        credits = defaultdict(list)
        for credit in self.invoices:
            if credit.total_amount < 0:
                credits[credit._mx_origin_invoices()[0]].append(credit)
        conceptos = [
            concepto for sale in sales
            for concepto in sale._mx_conceptos_publico(
                credits=credits.get(sale, []))]
        if not conceptos:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_global_empty'))
        if not SATCode.get('c_Moneda', self.currency.code):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_moneda',
                    currency=self.currency.rec_name))
        comprobante = cfdi.Comprobante(
            emisor_rfc=company.party.mx_rfc,
            emisor_nombre=company.party.name.upper(),
            emisor_regimen=company.mx_regimen_fiscal.code,
            lugar_expedicion=company.mx_lugar_expedicion.code,
            fecha=now.strftime('%Y-%m-%dT%H:%M:%S'),
            moneda=self.currency.code,
            tipo_cambio=self._mx_tipo_cambio(),
            forma_pago=self.forma_pago.code,
            metodo_pago='PUE',
            serie='G',
            folio=str(self.id),
            conceptos=conceptos,
            **sales[0]._mx_receptor_publico(),
            **informacion_global(periodicidad, self.end_date))
        if self.sustituye:
            comprobante.tipo_relacion = '04'  # Replacement
            comprobante.uuids_relacionados = [self.sustituye.mx_cfdi_uuid]
        total = cfdi.totals(comprobante)['total']
        amount = sum(i.total_amount for i in self.invoices)
        if total != amount:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_total_mismatch',
                    invoice=self.rec_name, cfdi=total, total=amount))
        return comprobante

    def _mx_tipo_cambio(self):
        "Pesos per unit of the currency, at the end of the period"
        pool = Pool()
        Currency = pool.get('currency.currency')
        if self.currency.code == 'MXN':
            return None
        with Transaction().set_context(date=self.end_date):
            mxn, = Currency.search([('code', '=', 'MXN')], limit=1)
            return Currency.compute(
                self.currency, Decimal(1), mxn, round=False)

    @classmethod
    def _mx_prepare_stamp(cls, globales):
        pool = Pool()
        Invoice = pool.get('account.invoice')
        for globale in globales:
            if not globale.mx_cfdi_signed:
                with Transaction().set_context(_check_access=False):
                    Invoice.lock(globale.invoices)
                    globale._update_credits()
                globale = cls(globale.id)
            super()._mx_prepare_stamp([globale])

    def _mx_set_cancel_status(self, status):
        pool = Pool()
        Invoice = pool.get('account.invoice')
        super()._mx_set_cancel_status(status)
        if status == 'cancelled':
            # They wait again for a global invoice
            with Transaction().set_context(_check_access=False):
                Invoice.write(list(self.__class__(self.id).invoices), {
                        'mx_global': None,
                        })

    @classmethod
    @ModelView.button
    def mx_stamp(cls, globales):
        cls._mx_prepare_stamp([
                g for g in globales
                if not g.mx_cfdi_uuid
                and g.mx_cfdi_state in {None, 'error', 'to_stamp'}])

    @classmethod
    @ModelView.button
    def mx_cancel(cls, globales):
        for globale in globales:
            if globale.mx_cfdi_state == 'stamped':
                globale._mx_set_cancel_status(globale._mx_cancel_sat())
        cls.save(globales)

    @classmethod
    @ModelView.button
    def mx_check_cancel(cls, globales):
        cls._mx_check_cancel(globales)


class CreateGlobal(Wizard):
    __name__ = 'mx.cfdi.global.create'

    start = StateView(
        'mx.cfdi.global.create.start',
        'account_invoice_mx_cfdi.global_create_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Create", 'create_', 'tryton-ok', default=True),
            ])
    create_ = StateAction('account_invoice_mx_cfdi.act_global')

    def do_create_(self, action):
        pool = Pool()
        Global = pool.get('mx.cfdi.global')
        globales = Global.create_for_period(
            self.start.company, self.start.periodicidad,
            self.start.start_date, self.start.end_date)
        if not globales:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_global_empty'))
        ids = [g.id for g in globales]
        action['pyson_domain'] = PYSONEncoder().encode([('id', 'in', ids)])
        action['domains'] = []
        data = {'res_id': ids}
        if len(ids) == 1:
            action['views'].reverse()
        return action, data


class CreateGlobalStart(ModelView):
    __name__ = 'mx.cfdi.global.create.start'

    company = fields.Many2One('company.company', "Company", required=True)
    periodicidad = fields.Many2One(
        'mx.sat.code', "Periodicity", required=True,
        domain=[('catalog', '=', 'c_Periodicidad')])
    date = fields.Date(
        "Date", required=True,
        help="Any day of the period. "
        "By default, that of the oldest sale that is pending.")
    start_date = fields.Date("Start Date", readonly=True)
    end_date = fields.Date("End Date", readonly=True)

    @classmethod
    def default_company(cls):
        return Transaction().context.get('company')

    @classmethod
    def default_periodicidad(cls):
        return cls._propose().get('periodicidad')

    @classmethod
    def default_date(cls):
        return cls._propose().get('date')

    @fields.depends('company', 'periodicidad', 'date')
    def on_change_company(self):
        if self.company:
            for name, value in self._propose(self.company.id).items():
                setattr(self, name, value)

    @classmethod
    def _propose(cls, company=None):
        "Period of the company with the oldest sale that is pending"
        pool = Pool()
        Company = pool.get('company.company')
        Date = pool.get('ir.date')
        Global = pool.get('mx.cfdi.global')
        Invoice = pool.get('account.invoice')
        company = company or cls.default_company()
        if not company:
            return {}
        company = Company(company)
        invoices = Invoice.search([
                Global.pending_domain(company),
                ('total_amount', '>=', 0),
                ], order=[('invoice_date', 'ASC')], limit=1)
        if invoices:
            date = invoices[0].invoice_date
        else:
            with Transaction().set_context(company=company.id):
                date = Date.today()
        periodicidad = company.mx_global_periodicidad
        return {
            'periodicidad': periodicidad.id if periodicidad else None,
            'date': date,
            }

    def _get_period(self):
        if self.periodicidad and self.date:
            return get_period(self.periodicidad.code, self.date)
        return None, None

    @fields.depends('periodicidad', 'date')
    def on_change_with_start_date(self):
        return self._get_period()[0]

    @fields.depends('periodicidad', 'date')
    def on_change_with_end_date(self):
        return self._get_period()[1]
