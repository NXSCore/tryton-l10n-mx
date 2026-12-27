# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import datetime as dt
from decimal import Decimal

from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction

from . import cfdi
from .comprobante import CFDI_FIELDS, ComprobanteMixin
from .exceptions import CFDIError

PUBLICO_GENERAL_RFC = 'XAXX010101000'
EXTRANJERO_RFC = 'XEXX010101000'


def sat_code(catalog, code):
    "Return the id of the SAT catalog record or None if not loaded"
    SATCode = Pool().get('mx.sat.code')
    record = SATCode.get(catalog, code)
    return record.id if record else None


class Invoice(ComprobanteMixin, metaclass=PoolMeta):
    __name__ = 'account.invoice'

    mx_is_cfdi = fields.Function(
        fields.Boolean("Is CFDI"), 'on_change_with_mx_is_cfdi')
    _mx_states = {
        'invisible': ~Eval('mx_is_cfdi'),
        'readonly': Eval('state').in_(['posted', 'paid', 'cancelled']),
        'required': Bool(Eval('mx_is_cfdi')) & (Eval('state') != 'draft'),
        }
    mx_uso_cfdi = fields.Many2One(
        'mx.sat.code', "CFDI Use", ondelete='RESTRICT', states=_mx_states,
        domain=[('catalog', '=', 'c_UsoCFDI')])
    mx_forma_pago = fields.Many2One(
        'mx.sat.code', "Payment Form", ondelete='RESTRICT',
        states=_mx_states, domain=[('catalog', '=', 'c_FormaPago')])
    mx_metodo_pago = fields.Many2One(
        'mx.sat.code', "Payment Method", ondelete='RESTRICT',
        states=_mx_states, domain=[('catalog', '=', 'c_MetodoPago')])
    mx_ppd = fields.Function(
        fields.Boolean("Installments or Deferred Payment"),
        'on_change_with_mx_ppd')
    mx_receptor_publico = fields.Function(
        fields.Boolean("General Public"),
        'on_change_with_mx_receptor_publico')
    mx_periodicidad = fields.Many2One(
        'mx.sat.code', "Periodicity", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Periodicidad')],
        states={
            'invisible': ~Eval('mx_receptor_publico'),
            'readonly': _mx_states['readonly'],
            },
        help="Period covered by the global invoice. "
        "Use Daily for a single sale.")
    del _mx_states
    mx_cancel_uuid_sustitucion = fields.Char(
        "Replacement UUID",
        states={
            'invisible': Eval('mx_cancel_motivo') != '01',
            'required': Eval('mx_cancel_motivo') == '01',
            'readonly': Eval('mx_cfdi_state') != 'stamped',
            })
    mx_pagos = fields.One2Many(
        'mx.cfdi.pago.documento', 'invoice', "Payment Complements",
        readonly=True, states={'invisible': ~Eval('mx_pagos')})

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._check_modify_exclude |= {
            *CFDI_FIELDS, 'mx_cancel_uuid_sustitucion', 'mx_pagos'}
        cls._buttons.update({
                'mx_stamp': {
                    'invisible': (
                        ~Eval('mx_is_cfdi')
                        | ~Eval('state').in_(['posted', 'paid'])
                        | Bool(Eval('mx_cfdi_uuid'))),
                    'depends': ['mx_is_cfdi', 'state', 'mx_cfdi_uuid'],
                    },
                'mx_check_cancel': {
                    'invisible': Eval('mx_cfdi_state') != 'cancel_pending',
                    'depends': ['mx_cfdi_state'],
                    },
                'mx_create_pagos': {
                    'invisible': (
                        ~Eval('mx_ppd')
                        | ~Eval('state').in_(['posted', 'paid'])
                        | ~Eval('payment_lines')),
                    'depends': ['mx_ppd', 'state', 'payment_lines'],
                    },
                })

    @classmethod
    def default_mx_uso_cfdi(cls):
        return sat_code('c_UsoCFDI', 'G03')

    @classmethod
    def default_mx_forma_pago(cls):
        return sat_code('c_FormaPago', '03')

    @classmethod
    def default_mx_metodo_pago(cls):
        return sat_code('c_MetodoPago', 'PUE')

    @classmethod
    def default_mx_periodicidad(cls):
        return sat_code('c_Periodicidad', '01')

    @fields.depends('party')
    def on_change_with_mx_receptor_publico(self, name=None):
        return bool(self.party and self.party.mx_receptor == 'publico')

    @fields.depends('mx_metodo_pago', methods=['on_change_with_mx_is_cfdi'])
    def on_change_with_mx_ppd(self, name=None):
        return bool(
            self.on_change_with_mx_is_cfdi()
            and self.mx_metodo_pago and self.mx_metodo_pago.code == 'PPD')

    @fields.depends('type', 'company')
    def on_change_with_mx_is_cfdi(self, name=None):
        return bool(
            self.type == 'out' and self.company
            and self.company.mx_cfdi_enabled)

    @fields.depends('party')
    def on_change_party(self):
        super().on_change_party()
        if self.party:
            if self.party.mx_receptor:
                self.mx_uso_cfdi = sat_code('c_UsoCFDI', 'S01')
            elif self.party.mx_uso_cfdi:
                self.mx_uso_cfdi = self.party.mx_uso_cfdi

    @fields.depends('mx_metodo_pago')
    def on_change_mx_metodo_pago(self):
        if self.mx_metodo_pago and self.mx_metodo_pago.code == 'PPD':
            self.mx_forma_pago = sat_code('c_FormaPago', '99')

    # -----------------------------------------------------------------
    # Building of the voucher
    # -----------------------------------------------------------------
    def _mx_fecha(self):
        now = self._mx_now()
        if self.invoice_date and self.invoice_date < now.date():
            # The SAT accepts up to 72 hours old
            fecha = dt.datetime.combine(self.invoice_date, dt.time(23, 59))
            if now - fecha > dt.timedelta(hours=72):
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_fecha_72h',
                        invoice=self.rec_name))
            return fecha.strftime('%Y-%m-%dT%H:%M:%S')
        return now.strftime('%Y-%m-%dT%H:%M:%S')

    def _mx_check_vigente(self, record, owner, name):
        "Check that the code of the SAT catalog is still valid"
        if not record.is_valid(self.invoice_date):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_sat_code_invalid',
                    invoice=self.rec_name,
                    field=owner.__names__(name)['field'],
                    code=record.rec_name))
        return record.code

    def _mx_receptor(self, uso=None):
        "Data of the recipient; `uso` is the c_UsoCFDI code if not its own"
        pool = Pool()
        SATCode = pool.get('mx.sat.code')
        CodigoPostal = pool.get('mx.sat.codigo_postal')
        rfc = self.party.mx_rfc
        receptor = self.party.mx_receptor
        address = self.invoice_address
        if receptor:
            values = {
                'receptor_domicilio_fiscal': (
                    self.company.mx_lugar_expedicion.code),
                'receptor_regimen': '616',
                'uso_cfdi': uso or 'S01',
                }
            if receptor == 'publico':
                values['receptor_rfc'] = PUBLICO_GENERAL_RFC
                values['receptor_nombre'] = 'PUBLICO EN GENERAL'
            else:
                values['receptor_rfc'] = EXTRANJERO_RFC
                values['receptor_nombre'] = self.party.name.upper()
                country = address.country if address else None
                tax_id = self.party_tax_identifier
                if (country and country.code3 and country.code3 != 'MEX'
                        and tax_id and tax_id.type != 'mx_vat'):
                    values['residencia_fiscal'] = country.code3
                    values['num_reg_id_trib'] = tax_id.code
            return values
        if not rfc:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_receptor_rfc',
                    party=self.party.rec_name))
        if not address or not address.postal_code:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_receptor_cp',
                    invoice=self.rec_name, party=self.party.rec_name))
        postal_code = address.postal_code.strip()
        if not CodigoPostal.search([('code', '=', postal_code)], limit=1):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_receptor_cp_sat',
                    party=self.party.rec_name, postal_code=postal_code))
        regimen = self.party.mx_regimen_fiscal
        if not regimen:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_receptor_regimen',
                    party=self.party.rec_name))
        persona = self.party.mx_persona
        if not getattr(regimen, persona):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_regimen_persona',
                    party=self.party.rec_name, regimen=regimen.rec_name,
                    persona=regimen.__names__(persona)['field']))
        uso = SATCode.get('c_UsoCFDI', uso) if uso else self.mx_uso_cfdi
        if not getattr(uso, persona) or not uso.allows_regimen(regimen.code):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_uso_regimen',
                    invoice=self.rec_name, uso=uso.rec_name,
                    regimen=regimen.rec_name))
        return {
            'receptor_rfc': rfc,
            'receptor_nombre': self.party.name.upper(),
            'receptor_domicilio_fiscal': postal_code,
            'receptor_regimen': self._mx_check_vigente(
                regimen, self.party, 'mx_regimen_fiscal'),
            'uso_cfdi': self._mx_check_vigente(
                uso, self, 'mx_uso_cfdi'),
            }

    def _mx_informacion_global(self):
        "Period of the general public invoice (c_Periodicidad, c_Meses)"
        date = self.invoice_date
        periodicidad = (
            self.mx_periodicidad.code if self.mx_periodicidad else '01')
        if periodicidad == '05':  # Bimonthly: codes 13 to 18
            meses = 12 + (date.month + 1) // 2
        else:
            meses = date.month
        return {
            'global_periodicidad': periodicidad,
            'global_meses': '%02d' % meses,
            'global_anio': date.year,
            }

    def _mx_locales(self, sign):
        "Local taxes of all the lines"
        pool = Pool()
        Tax = pool.get('account.tax')
        locales = []
        with Transaction().set_context(**self._get_tax_context()):
            for line in self.lines:
                if line.type != 'line':
                    continue
                quantity = Decimal(str(line.quantity)) * sign
                for row in Tax.compute(
                        Tax.browse(line.taxes), line.unit_price, quantity,
                        line.tax_date):
                    tax = row['tax']
                    if not tax.mx_local:
                        continue
                    if (tax.type != 'percentage'
                            or self.party.mx_receptor == 'publico'):
                        raise CFDIError(gettext(
                                'account_invoice_mx_cfdi.msg_tax_local',
                                invoice=self.rec_name, tax=tax.rec_name))
                    locales.append(cfdi.ImpuestoLocal(
                            nombre=tax.description,
                            tasa=abs(tax.rate) * 100,
                            importe=abs(row['amount']),
                            retencion=tax.rate < 0))
        return locales

    def _mx_conceptos(self, sign):
        pool = Pool()
        Tax = pool.get('account.tax')
        conceptos = []
        with Transaction().set_context(**self._get_tax_context()):
            for line in self.lines:
                if line.type != 'line':
                    continue
                quantity = Decimal(str(line.quantity)) * sign
                impuestos = []
                for row in Tax.compute(
                        Tax.browse(line.taxes), line.unit_price, quantity,
                        line.tax_date):
                    tax = row['tax']
                    if tax.mx_local:
                        continue
                    if not tax.mx_impuesto:
                        raise CFDIError(gettext(
                                'account_invoice_mx_cfdi.msg_tax_impuesto',
                                tax=tax.rec_name))
                    retencion = row['amount'] < 0 or (tax.rate or 0) < 0
                    base = row['base']
                    if tax.type == 'fixed':
                        # The base of a quota is the quantity
                        factor, tasa = 'Cuota', abs(tax.amount or 0)
                        base = quantity
                    else:
                        factor, tasa = tax.mx_tipo_factor or 'Tasa', abs(
                            tax.rate or 0)
                    impuestos.append(cfdi.Tax(
                            impuesto=tax.mx_impuesto.code,
                            tipo_factor=factor,
                            tasa=tasa,
                            base=abs(base),
                            importe=abs(row['amount']),
                            retencion=retencion))
                if self.party.mx_receptor == 'publico':
                    # Guide of the global invoice: generic codes and the number
                    # of the sale as identification
                    prodserv, descripcion = (
                        ('01010101', "Venta") if sign > 0
                        else ('84111506', "Refund"))
                    conceptos.append(cfdi.Concepto(
                            clave_prod_serv=prodserv,
                            no_identificacion=self.number,
                            cantidad=Decimal(1),
                            clave_unidad='ACT',
                            descripcion=descripcion,
                            valor_unitario=cfdi.money(
                                quantity * line.unit_price),
                            objeto_imp='02' if impuestos else '01',
                            impuestos=impuestos))
                    continue
                product = line.product
                template = product.template if product else None
                prodserv = template.mx_clave_prod_serv if template else None
                if not prodserv:
                    raise CFDIError(gettext(
                            'account_invoice_mx_cfdi.msg_line_prodserv',
                            invoice=self.rec_name,
                            line=line.rec_name))
                unidad = line.unit.mx_clave_unidad if line.unit else None
                if not unidad:
                    raise CFDIError(gettext(
                            'account_invoice_mx_cfdi.msg_line_unidad',
                            invoice=self.rec_name,
                            unit=line.unit.rec_name if line.unit else '-'))
                conceptos.append(cfdi.Concepto(
                        clave_prod_serv=self._mx_check_vigente(
                            prodserv, template, 'mx_clave_prod_serv'),
                        no_identificacion=product.code if product else None,
                        cantidad=quantity,
                        clave_unidad=self._mx_check_vigente(
                            unidad, line.unit, 'mx_clave_unidad'),
                        unidad=line.unit.name if line.unit else None,
                        descripcion=(
                            line.description
                            or (product.rec_name if product else '-')),
                        valor_unitario=line.unit_price,
                        objeto_imp='02' if impuestos else '01',
                        impuestos=impuestos))
        return conceptos

    def _mx_related_uuids(self):
        uuids = set()
        for line in self.lines:
            origin = getattr(line, 'origin', None)
            if not origin or origin.__name__ != 'account.invoice.line':
                continue
            if origin.invoice.mx_cfdi_uuid:
                uuids.add(origin.invoice.mx_cfdi_uuid)
            elif origin.invoice.mx_cfdi_state in {'to_stamp', 'error'}:
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_origin_not_stamped',
                        origin=origin.invoice.rec_name,
                        invoice=self.rec_name))
        return sorted(uuids)

    def mx_get_comprobante(self):
        pool = Pool()
        Currency = pool.get('currency.currency')
        company = self.company
        emisor_rfc = company.party.mx_rfc
        if not emisor_rfc:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_emisor_rfc',
                    company=company.rec_name))
        sign = -1 if self.total_amount < 0 else 1
        tipo_cambio = None
        if self.currency.code != 'MXN':
            with Transaction().set_context(date=self.currency_date):
                mxn, = Currency.search([('code', '=', 'MXN')], limit=1)
                tipo_cambio = Currency.compute(
                    self.currency, Decimal(1), mxn, round=False)
        if not sat_code('c_Moneda', self.currency.code):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_moneda',
                    currency=self.currency.rec_name))
        metodo = self.mx_metodo_pago.code
        forma = self._mx_check_vigente(
            self.mx_forma_pago, self, 'mx_forma_pago')
        comprobante = cfdi.Comprobante(
            emisor_rfc=emisor_rfc,
            emisor_nombre=company.party.name.upper(),
            emisor_regimen=self._mx_check_vigente(
                company.mx_regimen_fiscal, company, 'mx_regimen_fiscal'),
            lugar_expedicion=company.mx_lugar_expedicion.code,
            fecha=self._mx_fecha(),
            moneda=self.currency.code,
            tipo_cambio=tipo_cambio,
            tipo_comprobante='E' if sign < 0 else 'I',
            forma_pago='99' if metodo == 'PPD' else forma,
            metodo_pago=metodo,
            folio=self.number,
            condiciones_pago=(
                self.payment_term.name[:1000] if self.payment_term else None),
            conceptos=self._mx_conceptos(sign),
            locales=self._mx_locales(sign),
            **self._mx_receptor())
        if self.party.mx_receptor == 'publico' and sign > 0:
            if metodo == 'PPD':
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_global_ppd',
                        invoice=self.rec_name))
            for name, value in self._mx_informacion_global().items():
                setattr(comprobante, name, value)
        related = self._mx_related_uuids()
        if related:
            comprobante.tipo_relacion = '01'  # Credit note
            comprobante.uuids_relacionados = related
        total = cfdi.totals(comprobante)['total']
        if total != abs(self.total_amount):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_total_mismatch',
                    invoice=self.rec_name, cfdi=total,
                    total=abs(self.total_amount)))
        return comprobante

    # -----------------------------------------------------------------
    # Stamping and cancellation
    # -----------------------------------------------------------------
    @classmethod
    @ModelView.button
    def mx_stamp(cls, invoices):
        cls._mx_prepare_stamp([
                i for i in invoices
                if i.mx_is_cfdi and not i.mx_cfdi_uuid
                and i.state in {'posted', 'paid'}])

    @classmethod
    def mx_cron(cls):
        "Scheduled task: retry the stamps and check the cancellations"
        Pago = Pool().get('mx.cfdi.pago')
        cls._mx_retry()
        Pago._mx_retry()

    @classmethod
    def _post(cls, invoices):
        # `process` calls _post again with invoices already posted
        to_stamp = [
            i for i in invoices
            if i.mx_is_cfdi and not i.mx_cfdi_state
            and (not i.move or i.move.state != 'posted')]
        super()._post(invoices)
        cls._mx_prepare_stamp(to_stamp)

    def _mx_cancel_sat(self, sustitucion=None):
        if not self.company.cancel_invoice_out:
            # The same check as account_invoice, but before calling the PAC
            raise AccessError(gettext(
                    'account_invoice.msg_invoice_customer_cancel_move',
                    invoice=self.rec_name))
        return super()._mx_cancel_sat(
            sustitucion or self.mx_cancel_uuid_sustitucion)

    @classmethod
    @ModelView.button
    def cancel(cls, invoices):
        to_cancel, changed = [], []
        for invoice in invoices:
            if (invoice.state, 'cancelled') not in cls._transitions:
                continue
            if invoice.mx_cfdi_state == 'to_stamp':
                raise AccessError(gettext(
                        'account_invoice_mx_cfdi.msg_cancel_to_stamp',
                        invoice=invoice.rec_name))
            # With cancel_move it was cancelled by a credit note with refund:
            # the income CFDI is still valid and the expense one relates to it.
            if (invoice.mx_cfdi_state not in {'stamped', 'cancel_pending'}
                    or invoice.cancel_move):
                to_cancel.append(invoice)
                continue
            if invoice.mx_cfdi_state == 'cancel_pending':
                status = invoice._mx_sat_status()
            else:
                status = invoice._mx_cancel_sat()
            invoice._mx_set_cancel_status(status)
            if status == 'cancelled':
                to_cancel.append(invoice)
            changed.append(invoice)
        cls.save(changed)
        super().cancel(to_cancel)

    @classmethod
    @ModelView.button
    def mx_check_cancel(cls, invoices):
        cls._mx_check_cancel(invoices)

    @classmethod
    def _mx_check_cancel(cls, invoices):
        cancelled = super()._mx_check_cancel(invoices)
        with Transaction().set_context(_skip_warnings=True):
            super().cancel(cancelled)
        return cancelled

    # -----------------------------------------------------------------
    # Payment complements
    # -----------------------------------------------------------------
    def pay_invoice(self, amount, payment_method, *args, **kwargs):
        forma_pago = payment_method.mx_forma_pago
        moneda = payment_method.mx_moneda_pago
        with Transaction().set_context(
                mx_forma_pago=forma_pago.id if forma_pago else None,
                mx_moneda_pago=moneda.id if moneda else None):
            return super().pay_invoice(
                amount, payment_method, *args, **kwargs)

    @classmethod
    def add_payment_lines(cls, payments):
        pool = Pool()
        Pago = pool.get('mx.cfdi.pago')
        super().add_payment_lines(payments)
        Pago.create_from_lines(payments)

    @classmethod
    def remove_payment_lines(cls, lines):
        pool = Pool()
        Pago = pool.get('mx.cfdi.pago')
        Pago.remove_lines(lines)
        super().remove_payment_lines(lines)

    @classmethod
    @ModelView.button
    def mx_create_pagos(cls, invoices):
        "Prepare the missing complements, e.g. if one was cancelled"
        pool = Pool()
        Pago = pool.get('mx.cfdi.pago')
        Pago.create_from_lines({i: i.payment_lines for i in invoices})

    def _credit(self, **values):
        credit = super()._credit(**values)
        # Returns, discounts or allowances
        credit.mx_uso_cfdi = sat_code('c_UsoCFDI', 'G02')
        credit.mx_metodo_pago = sat_code('c_MetodoPago', 'PUE')
        if self.mx_forma_pago and self.mx_forma_pago.code != '99':
            credit.mx_forma_pago = self.mx_forma_pago
        else:
            credit.mx_forma_pago = sat_code('c_FormaPago', '15')
        return credit

    @classmethod
    def copy(cls, invoices, default=None):
        default = default.copy() if default is not None else {}
        for name in [*CFDI_FIELDS, 'mx_cancel_uuid_sustitucion', 'mx_pagos']:
            default.setdefault(name, None)
        return super().copy(invoices, default=default)


class PaymentMethod(metaclass=PoolMeta):
    __name__ = 'account.invoice.payment.method'
    mx_forma_pago = fields.Many2One(
        'mx.sat.code', "SAT Payment Form", ondelete='RESTRICT',
        domain=[
            ('catalog', '=', 'c_FormaPago'),
            ('code', '!=', '99'),
            ],
        help="Proposed on the payment complements.")
    mx_moneda_pago = fields.Many2One(
        'currency.currency', "Payment Currency", ondelete='RESTRICT',
        help="The currency in which the payments are received, proposed on "
        "the payment complements. Leave empty to use that of the move.")
