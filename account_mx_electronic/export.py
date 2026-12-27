# This file is part of account_mx_electronic.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import calendar
import datetime as dt
from decimal import Decimal

from sql.aggregate import Sum
from sql.functions import Extract

from trytond import backend
from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.model.exceptions import ValidationError
from trytond.pool import Pool
from trytond.pyson import Bool, Eval
from trytond.tools import sqlite_apply_types
from trytond.transaction import Transaction
from trytond.wizard import Button, StateTransition, StateView, Wizard

from . import contabilidad

CIERRE = 13
MESES = (
    "January February March April May June July August September October "
    "November December").split()


class ExportError(ValidationError):
    pass


class ExportStart(ModelView):
    __name__ = 'account.mx.electronic.start'
    __string__ = "Electronic Accounting"
    company = fields.Many2One(
        'company.company', "Company", required=True, readonly=True)
    tipo = fields.Selection([
            ('catalogo', "Chart of Accounts"),
            ('balanza', "Trial Balance"),
            ('polizas', "Journal Entries of the Period"),
            ('auxiliar', "Account Ledger"),
            ], "File", required=True, sort=False)
    anio = fields.Integer(
        "Year", required=True,
        domain=[('anio', '>=', 2015), ('anio', '<=', 2099)])
    mes = fields.Selection(
        [(str(i), "%02d - %s" % (i, name))
            for i, name in enumerate(MESES, 1)]
        + [(str(CIERRE), "13 - Year-End Closing")],
        "Month", required=True, sort=False,
        help="Month 13 is only for the trial balance and includes the moves "
        "of the adjustment periods.")
    _balanza = Eval('tipo') == 'balanza'
    tipo_envio = fields.Selection([
            ('N', "Normal"),
            ('C', "Complementary"),
            ], "Submission Type", sort=False,
        states={'invisible': ~_balanza, 'required': _balanza})
    fecha_modificacion = fields.Date(
        "Last Accounting Change",
        states={
            'invisible': ~_balanza | (Eval('tipo_envio') != 'C'),
            'required': _balanza & (Eval('tipo_envio') == 'C'),
            })
    _solicitud = Eval('tipo').in_(['polizas', 'auxiliar'])
    tipo_solicitud = fields.Selection([
            (None, ""),
            ('AF', "Audit"),
            ('FC', "Cross Audit"),
            ('DE', "Refund"),
            ('CO', "Offset"),
            ], "Request Type", sort=False,
        states={'invisible': ~_solicitud, 'required': _solicitud})
    _orden = _solicitud & Eval('tipo_solicitud').in_(['AF', 'FC'])
    num_orden = fields.Char(
        "Order Number",
        states={'invisible': ~_orden, 'required': _orden},
        help="For example ABC1234567/26")
    _tramite = _solicitud & Eval('tipo_solicitud').in_(['DE', 'CO'])
    num_tramite = fields.Char(
        "Procedure Number",
        states={'invisible': ~_tramite, 'required': _tramite},
        help="For example AB123456789012")
    del _balanza, _solicitud, _orden, _tramite

    @classmethod
    def default_company(cls):
        return Transaction().context.get('company')

    @classmethod
    def default_tipo(cls):
        return 'balanza'

    @classmethod
    def default_tipo_envio(cls):
        return 'N'

    @classmethod
    def _last_month(cls):
        today = Pool().get('ir.date').today()
        return today.replace(day=1) - dt.timedelta(days=1)

    @classmethod
    def default_anio(cls):
        return cls._last_month().year

    @classmethod
    def default_mes(cls):
        return str(cls._last_month().month)


class ExportResult(ModelView):
    __name__ = 'account.mx.electronic.result'
    __string__ = "Electronic Accounting"
    archivo = fields.Binary("File", readonly=True, filename='nombre')
    nombre = fields.Char("Name", readonly=True)
    avisos = fields.Text(
        "Warnings", readonly=True, states={'invisible': ~Bool(Eval('avisos'))})


class Export(Wizard):
    __name__ = 'account.mx.electronic'
    __string__ = "Electronic Accounting"
    start = StateView('account.mx.electronic.start',
        'account_mx_electronic.export_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Generate", 'generate', 'tryton-ok', default=True),
            ])
    generate = StateTransition()
    result = StateView('account.mx.electronic.result',
        'account_mx_electronic.export_result_view_form', [
            Button("Close", 'end', 'tryton-close', default=True),
            ])

    def transition_generate(self):
        tipo, anio, mes = (
            self.start.tipo, self.start.anio, int(self.start.mes))
        company = Pool().get('company.company')(
            Transaction().context['company'])
        rfc = company.party.mx_rfc
        if not rfc:
            raise ExportError(gettext(
                    'account_invoice_mx_cfdi.msg_emisor_rfc',
                    company=company.rec_name))
        if company.currency.code != 'MXN':
            raise ExportError(gettext(
                    'account_mx_electronic.msg_currency',
                    company=company.rec_name))
        if mes == CIERRE and tipo != 'balanza':
            raise ExportError(gettext('account_mx_electronic.msg_month_13'))

        avisos = []
        cuentas = self._cuentas(company, anio, mes, avisos)
        header = rfc, anio, mes
        if tipo in {'polizas', 'auxiliar'}:
            polizas = self._polizas(company, anio, mes, cuentas, avisos)
            solicitud = {
                'tipo_solicitud': self.start.tipo_solicitud,
                'num_orden': self.start.num_orden,
                'num_tramite': self.start.num_tramite,
                }
        # In the order of the tree each account goes after its parent
        lista = list(cuentas.values())
        if tipo == 'balanza':
            lista = [c for c in lista if c.activa]
        if not lista or (
                tipo in {'polizas', 'auxiliar'} and not polizas):
            raise ExportError(gettext('account_mx_electronic.msg_empty'))
        try:
            if tipo == 'catalogo':
                xml = contabilidad.catalogo(*header, lista)
            elif tipo == 'balanza':
                fecha = self.start.fecha_modificacion
                xml = contabilidad.balanza(
                    *header, lista, tipo_envio=self.start.tipo_envio,
                    fecha_modificacion=fecha.isoformat() if fecha else None)
            elif tipo == 'polizas':
                xml = contabilidad.polizas(*header, polizas, **solicitud)
            else:
                xml = contabilidad.auxiliar(
                    *header, lista, polizas, **solicitud)
        except contabilidad.SchemaError as error:
            raise ExportError(gettext(
                    'account_mx_electronic.msg_schema',
                    error=str(error))) from error
        name = contabilidad.nombre(
            tipo, *header, tipo_envio=self.start.tipo_envio)
        self.result.nombre = name + '.zip'
        self.result.archivo = contabilidad.comprimir(name, xml)
        self.result.avisos = '\n'.join(avisos)
        return 'result'

    def default_result(self, fields):
        result = {
            'archivo': self.result.archivo,
            'nombre': self.result.nombre,
            'avisos': self.result.avisos,
            }
        self.result.archivo = None  # It is not stored in the session
        return result

    # -----------------------------------------------------------------
    # Accounting data
    # -----------------------------------------------------------------
    @classmethod
    def _where(cls, move, period, anio, mes):
        """Conditions for the previous moves and for those of the period.

        The adjustment periods only count on the month 13 of their year.
        """
        ajuste = period.type == 'adjustment'
        normal = period.type == 'standard'
        year = Extract('YEAR', period.end_date)
        if mes == CIERRE:
            inicio = dt.date(anio + 1, 1, 1)
            actual = ajuste & (year == anio)
        else:
            inicio = dt.date(anio, mes, 1)
            fin = dt.date(anio, mes, calendar.monthrange(anio, mes)[1])
            actual = normal & (move.date >= inicio) & (move.date <= fin)
        previo = (normal & (move.date < inicio)) | (ajuste & (year < anio))
        return previo, actual

    @classmethod
    def _sumas(cls, company, anio, mes):
        "Return {account: (debit, credit)} before and during the period"
        pool = Pool()
        move = pool.get('account.move').__table__()
        line = pool.get('account.move.line').__table__()
        period = pool.get('account.period').__table__()
        cursor = Transaction().connection.cursor()
        result = []
        for where in cls._where(move, period, anio, mes):
            query = (line
                .join(move, condition=line.move == move.id)
                .join(period, condition=move.period == period.id)
                .select(
                    line.account,
                    Sum(line.debit).as_('debit'),
                    Sum(line.credit).as_('credit'),
                    where=(move.company == company.id)
                    & (move.state == 'posted') & where,
                    group_by=line.account))
            if backend.name == 'sqlite':
                sqlite_apply_types(query, [None, 'NUMERIC', 'NUMERIC'])
            cursor.execute(*query)
            result.append({
                    account: (debit or Decimal(0), credit or Decimal(0))
                    for account, debit, credit in cursor})
        return result

    def _cuentas(self, company, anio, mes, avisos):
        """Return {id: Cuenta} with grouping code, in the order of the tree.

        The amounts include those of the subaccounts.
        """
        pool = Pool()
        Account = pool.get('account.account')
        inicial, actual = self._sumas(company, anio, mes)
        with Transaction().set_context(active_test=False):
            accounts = Account.search([
                    ('company', '=', company.id),
                    ('active', 'in', [True, False]),
                    ], order=[('left', 'ASC')])

        used = inicial.keys() | actual.keys()
        missing = [
            a for a in accounts
            if a.id in used and not (a.mx_codigo_agrupador and a.code)]
        if missing:
            names = '\n'.join('- ' + a.rec_name for a in missing[:10])
            if len(missing) > 10:
                names += '\n- …'
            raise ExportError(gettext(
                    'account_mx_electronic.msg_accounts_missing',
                    count=len(missing), accounts=names))

        cuentas, numbers = {}, set()
        for account in accounts:
            if not (account.mx_codigo_agrupador and account.code):
                continue
            if not account.active and account.id not in used:
                continue
            if account.code in numbers:
                raise ExportError(gettext(
                        'account_mx_electronic.msg_account_duplicate',
                        code=account.code))
            numbers.add(account.code)
            parent = account.parent
            while parent and parent.id not in cuentas:
                parent = parent.parent
            mayor = cuentas[parent.id] if parent else None
            cuentas[account.id] = contabilidad.Cuenta(
                numero=account.code,
                nombre=account.name,
                naturaleza=account.mx_naturaleza_used,
                codigo_agrupador=account.mx_codigo_agrupador.code,
                nivel=mayor.nivel + 1 if mayor else 1,
                padre=mayor.numero if mayor else None)

        for account in accounts:
            if account.id not in used:
                continue
            debe_i, haber_i = inicial.get(account.id, (0, 0))
            debe, haber = actual.get(account.id, (0, 0))
            node = account
            while node:
                cuenta = cuentas.get(node.id)
                if cuenta is not None:
                    cuenta.debe_inicial += debe_i
                    cuenta.haber_inicial += haber_i
                    cuenta.debe += debe
                    cuenta.haber += haber
                node = node.parent

        drafts = self._moves(company, anio, mes, 'draft', count=True)
        if drafts:
            avisos.append(gettext(
                    'account_mx_electronic.msg_draft_moves', count=drafts))
        return cuentas

    @classmethod
    def _moves(cls, company, anio, mes, state, count=False):
        Move = Pool().get('account.move')
        domain = [
            ('company', '=', company.id),
            ('state', '=', state),
            ]
        if mes == CIERRE:
            domain += [
                ('period.type', '=', 'adjustment'),
                ('period.end_date', '>=', dt.date(anio, 1, 1)),
                ('period.end_date', '<=', dt.date(anio, 12, 31)),
                ]
        else:
            last = calendar.monthrange(anio, mes)[1]
            domain += [
                ('period.type', '=', 'standard'),
                ('date', '>=', dt.date(anio, mes, 1)),
                ('date', '<=', dt.date(anio, mes, last)),
                ]
        return Move.search(
            domain, order=[('date', 'ASC'), ('id', 'ASC')], count=count)

    def _polizas(self, company, anio, mes, cuentas, avisos):
        polizas, without = [], set()
        for move in self._moves(company, anio, mes, 'posted'):
            comprobantes = self._comprobantes(move, without)
            concepto = move.description or self._concepto(move)
            polizas.append(contabilidad.Poliza(
                    numero='%s-%s' % (
                        move.journal.code or move.journal.id, move.number),
                    fecha=move.date,
                    concepto=concepto,
                    transacciones=[contabilidad.Transaccion(
                            cuenta=cuentas[line.account.id],
                            concepto=line.description,
                            debe=line.debit,
                            haber=line.credit,
                            comprobantes=comprobantes)
                        for line in move.lines]))
        if without:
            names = sorted(i.rec_name for i in without)
            avisos.append(gettext(
                    'account_mx_electronic.msg_invoices_without_uuid',
                    count=len(names), invoices=', '.join(names[:20])))
        return polizas

    @classmethod
    def _concepto(cls, move):
        """For example "Factura 8 - Cliente", or the journal without origin"""
        if not move.origin:
            return move.journal.rec_name
        concepto = '%s %s' % (
            move.origin.__names__()['model'], move.origin.rec_name)
        party = getattr(move.origin, 'party', None)
        if party:
            concepto += ' - ' + party.rec_name
        return concepto

    def _comprobantes(self, move, without):
        "Vouchers of the invoices that the move posts or pays"
        pool = Pool()
        Invoice = pool.get('account.invoice')
        Pago = pool.get('mx.cfdi.pago')
        invoices = []
        if isinstance(move.origin, Invoice):
            invoices.append(move.origin)
        for line in move.lines:
            if line.invoice_payment:
                invoices.append(line.invoice_payment)
        comprobantes = []
        for invoice in dict.fromkeys(invoices):
            comprobante = self._comprobante(invoice)
            if comprobante:
                # Several sales can be on the same global invoice
                if comprobante not in comprobantes:
                    comprobantes.append(comprobante)
            else:
                without.add(invoice)
        for pago in Pago.search([
                    ('move', '=', move.id),
                    ('mx_cfdi_state', 'in', ['stamped', 'cancel_pending']),
                    ]):
            comprobantes.append(contabilidad.Comprobante(
                    total=pago.amount,
                    uuid=pago.mx_cfdi_uuid,
                    rfc=self._rfc(pago.party),
                    **self._currency(pago.currency, pago.date)))
        return comprobantes

    @classmethod
    def _rfc(cls, party):
        return party.mx_rfc or (
            'XAXX010101000' if party.mx_receptor == 'publico'
            else 'XEXX010101000')

    @classmethod
    def _comprobante(cls, invoice):
        party = invoice.party
        uuid = (
            invoice.mx_uuid_recibido if invoice.type == 'in'
            else invoice.mx_uuid_vigente)
        total = abs(invoice.total_amount)
        if invoice.type == 'out' and uuid and not invoice.mx_cfdi_uuid:
            total = invoice.mx_global.amount
        values = {
            'total': total,
            **cls._currency(invoice.currency, invoice.currency_date),
            }
        if uuid:
            return contabilidad.Comprobante(
                uuid=uuid.upper(), rfc=cls._rfc(party), **values)
        if invoice.type == 'in' and party.mx_receptor == 'extranjero':
            tax_id = invoice.party_tax_identifier
            return contabilidad.Comprobante(
                folio_extranjero=invoice.reference or invoice.number,
                tax_id=tax_id.code if tax_id else None, **values)

    @classmethod
    def _currency(cls, currency, date):
        pool = Pool()
        Currency = pool.get('currency.currency')
        values = {'moneda': currency.code}
        if currency.code != 'MXN':
            mxn, = Currency.search([('code', '=', 'MXN')], limit=1)
            with Transaction().set_context(date=date):
                values['tipo_cambio'] = Currency.compute(
                    currency, Decimal(1), mxn, round=False)
        return values
