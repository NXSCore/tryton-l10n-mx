# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import datetime as dt
from decimal import Decimal

from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.modules.currency.fields import Monetary
from trytond.modules.product import price_digits, round_price
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction

from . import cfdi
from .comprobante import CFDI_FIELDS, ComprobanteMixin
from .exceptions import CFDIError
from .globales import informacion_global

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
    mx_agrupar = fields.Boolean(
        "Include in Global Invoice",
        states={
            'invisible': ~Eval('mx_receptor_publico'),
            'readonly': _mx_states['readonly'],
            },
        help="Report the sale on the global invoice of the period, "
        "instead of on its own CFDI.")
    mx_global = fields.Many2One(
        'mx.cfdi.global', "Global Invoice", ondelete='SET NULL',
        states={
            'invisible': ~Eval('mx_global'),
            # It is changed from the draft of the global invoice
            'readonly': Eval('mx_cfdi_state') != 'to_global',
            })
    mx_periodicidad = fields.Many2One(
        'mx.sat.code', "Periodicity", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Periodicidad')],
        states={
            'invisible': ~Eval('mx_receptor_publico') | Eval('mx_agrupar'),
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
            *CFDI_FIELDS, 'mx_cancel_uuid_sustitucion', 'mx_pagos',
            'mx_global'}
        cls._buttons.update({
                'mx_stamp': {
                    'invisible': (
                        ~Eval('mx_is_cfdi')
                        | ~Eval('state').in_(['posted', 'paid'])
                        | Bool(Eval('mx_cfdi_uuid'))
                        | Bool(Eval('mx_global'))),
                    'depends': [
                        'mx_is_cfdi', 'state', 'mx_cfdi_uuid', 'mx_global'],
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

    @classmethod
    def default_mx_agrupar(cls):
        Company = Pool().get('company.company')
        company = cls.default_company()
        return bool(company and Company(company).mx_global_periodicidad)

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

    def _mx_receptor_publico(self, uso=None):
        return {
            'receptor_rfc': PUBLICO_GENERAL_RFC,
            'receptor_nombre': 'PUBLICO EN GENERAL',
            'receptor_domicilio_fiscal': self.company.mx_lugar_expedicion.code,
            'receptor_regimen': '616',
            'uso_cfdi': uso or 'S01',
            }

    def _mx_receptor(self, uso=None):
        "Data of the recipient; `uso` is the c_UsoCFDI code if not its own"
        pool = Pool()
        SATCode = pool.get('mx.sat.code')
        CodigoPostal = pool.get('mx.sat.codigo_postal')
        rfc = self.party.mx_rfc
        receptor = self.party.mx_receptor
        address = self.invoice_address
        if receptor == 'publico':
            return self._mx_receptor_publico(uso)
        if receptor:
            values = {
                'receptor_rfc': EXTRANJERO_RFC,
                'receptor_nombre': self.party.name.upper(),
                'receptor_domicilio_fiscal': (
                    self.company.mx_lugar_expedicion.code),
                'receptor_regimen': '616',
                'uso_cfdi': uso or 'S01',
                }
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
        return informacion_global(
            self.mx_periodicidad.code if self.mx_periodicidad else '01',
            self.invoice_date)

    def _mx_line_taxes(self, line, quantity):
        "Taxes of a line, as computed by the invoice"
        Tax = Pool().get('account.tax')
        with Transaction().set_context(**self._get_tax_context()):
            return Tax.compute(
                Tax.browse(line.taxes), line.unit_price, quantity,
                line.tax_date)

    def _mx_locales(self, sign):
        "Local taxes of all the lines"
        locales = []
        for line in self.lines:
            if line.type != 'line':
                continue
            quantity = Decimal(str(line.quantity)) * sign
            for row in self._mx_line_taxes(line, quantity):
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
                        importe=row['amount'].copy_sign(
                            row['amount'] * tax.rate),
                        retencion=tax.rate < 0))
        return locales

    def _mx_concepto(self, line, sign):
        """Amounts and federal taxes of a line.

        They are negative if the line reduces the voucher, like a discount.
        """
        quantity = Decimal(str(line.quantity)) * sign
        impuestos = []
        for row in self._mx_line_taxes(line, quantity):
            tax = row['tax']
            if tax.mx_local:
                continue
            if not tax.mx_impuesto:
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_tax_impuesto',
                        tax=tax.rec_name))
            if tax.type == 'fixed':
                # The base of a quota is the quantity
                rate, factor = tax.amount or Decimal(0), 'Cuota'
                base = quantity
            else:
                rate = tax.rate or Decimal(0)
                factor = tax.mx_tipo_factor or 'Tasa'
                base = row['base']
            impuestos.append(cfdi.Tax(
                    impuesto=tax.mx_impuesto.code,
                    tipo_factor=factor,
                    tasa=abs(rate),
                    base=base,
                    importe=row['amount'] * (-1 if rate < 0 else 1),
                    retencion=rate < 0))
        price, descuento = line.unit_price, Decimal(0)
        if line.mx_precio_lista and line.mx_precio_lista > price >= 0:
            price = line.mx_precio_lista
            descuento = (
                cfdi.money(quantity * price)
                - cfdi.money(quantity * line.unit_price))
        return cfdi.Concepto(
            clave_prod_serv=None,
            clave_unidad=None,
            cantidad=quantity,
            descripcion=line.description or (
                line.product.rec_name if line.product else '-'),
            valor_unitario=price,
            descuento=descuento,
            objeto_imp='02' if impuestos else '01',
            impuestos=impuestos)

    def _mx_conceptos(self, sign):
        if self.party.mx_receptor == 'publico':
            return self._mx_conceptos_publico(sign)
        conceptos = []
        for line in self.lines:
            if line.type != 'line':
                continue
            concepto = self._mx_concepto(line, sign)
            conceptos.append(concepto)
            if concepto.neto < 0:
                # It will be a discount of the other lines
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
            concepto.clave_prod_serv = self._mx_check_vigente(
                prodserv, template, 'mx_clave_prod_serv')
            concepto.clave_unidad = self._mx_check_vigente(
                unidad, line.unit, 'mx_clave_unidad')
            concepto.no_identificacion = product.code
            concepto.unidad = line.unit.name
        try:
            return cfdi.distribute_discounts(conceptos)
        except cfdi.NegativeError as error:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_line_negative',
                    invoice=self.rec_name, line=str(error))) from error

    def _mx_conceptos_publico(self, sign=1, credits=()):
        """Lines for a sale to the general public.

        `credits` are the credit notes to subtract from it.
        """
        self._mx_locales(sign)  # They are not allowed
        partidas = {}
        for invoice in [self, *credits]:
            for line in invoice.lines:
                if line.type != 'line':
                    continue
                concepto = invoice._mx_concepto(line, sign)
                if sign > 0 and any(x.retencion for x in concepto.impuestos):
                    raise CFDIError(gettext(
                            'account_invoice_mx_cfdi.msg_global_retencion',
                            invoice=self.rec_name))
                key = line
                if invoice != self:
                    key = line.origin
                    if (getattr(key, '__name__', None) != line.__name__
                            or key not in partidas):
                        key = line
                partidas.setdefault(key, []).append(concepto)
        folio, values = self.number, {}
        if sign < 0:
            values = {
                'clave': '84111506',
                'descripcion': "Devolución de mercancías",
                }
            # The guide identifies the sale, not the credit note
            origins = self._mx_origin_invoices()
            if len(origins) == 1:
                folio = origins[0].number
        try:
            return cfdi.ticket(folio, list(partidas.values()), **values)
        except cfdi.NegativeError as error:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_global_negative',
                    invoice=self.rec_name)) from error

    def _mx_origin_invoices(self):
        "The invoices that are credited"
        invoices = []
        for line in self.lines:
            origin = getattr(line, 'origin', None)
            if (origin and origin.__name__ == 'account.invoice.line'
                    and origin.invoice and origin.invoice not in invoices):
                invoices.append(origin.invoice)
        return invoices

    @property
    def mx_uuid_vigente(self):
        "Fiscal folio of its CFDI, or of the global invoice that includes it"
        if self.mx_cfdi_uuid:
            return self.mx_cfdi_uuid
        if self.mx_global and self.mx_global.mx_cfdi_state in {
                'stamped', 'cancel_pending'}:
            return self.mx_global.mx_cfdi_uuid

    def _mx_is_to_group(self):
        "Whether it is reported on a global invoice instead of its own CFDI"
        if self.total_amount >= 0:
            return bool(
                self.mx_agrupar and self.party.mx_receptor == 'publico')
        # The return of a sale that has not been reported yet
        origins = self._mx_origin_invoices()
        return bool(origins) and all(
            i.mx_cfdi_state == 'to_global'
            and (not i.mx_global or i.mx_global.is_open)
            for i in origins)

    @classmethod
    def _mx_group(cls, invoices):
        "Leave the invoices waiting for the global invoice"
        for invoice in invoices:
            sign = -1 if invoice.total_amount < 0 else 1
            if sign > 0 and invoice.mx_ppd:
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_global_ppd',
                        invoice=invoice.rec_name))
            # Raise now the errors of the taxes
            invoice._mx_conceptos_publico(sign)
            if sign < 0:
                globales = {
                    i.mx_global for i in invoice._mx_origin_invoices()}
                if len(globales) == 1:
                    invoice.mx_global, = globales
            invoice.mx_cfdi_state = 'to_global'
        cls.save(invoices)

    def _mx_related_uuids(self):
        uuids = set()
        for origin in self._mx_origin_invoices():
            if uuid := origin.mx_uuid_vigente:
                uuids.add(uuid)
            elif origin.mx_cfdi_state in {'to_stamp', 'error', 'to_global'}:
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_origin_not_stamped',
                        origin=origin.rec_name,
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
                self.payment_term.name[:1000]
                if self.payment_term and self.party.mx_receptor != 'publico'
                else None),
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
                if i.mx_is_cfdi and not i.mx_cfdi_uuid and not i.mx_global
                and i.state in {'posted', 'paid'}])

    @classmethod
    def mx_cron(cls):
        "Scheduled task: retry the stamps and check the cancellations"
        pool = Pool()
        Pago = pool.get('mx.cfdi.pago')
        Global = pool.get('mx.cfdi.global')
        cls._mx_retry()
        Pago._mx_retry()
        Global._mx_retry()

    @classmethod
    def _post(cls, invoices):
        # `process` calls _post again with invoices already posted
        to_stamp = [
            i for i in invoices
            if i.mx_is_cfdi and not i.mx_cfdi_state
            and (not i.move or i.move.state != 'posted')]
        super()._post(invoices)
        to_group = [i for i in to_stamp if i._mx_is_to_group()]
        cls._mx_group(to_group)
        cls._mx_prepare_stamp([i for i in to_stamp if i not in to_group])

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
            if invoice.mx_cfdi_state == 'to_global':
                if invoice._mx_ungroup():
                    changed.append(invoice)
                to_cancel.append(invoice)
                continue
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

    def _mx_ungroup(self):
        "Prepare the cancellation of a sale that waits for the global invoice"
        cls = self.__class__
        if self.mx_global and not self.mx_global.is_open:
            if self.cancel_move:
                # The credit note is reported
                return False
            raise AccessError(gettext(
                    'account_invoice_mx_cfdi.msg_cancel_global',
                    invoice=self.rec_name,
                    globale=self.mx_global.rec_name))
        # There is nothing to report, neither of its credit notes
        credits = cls.search([
                ('lines.origin.invoice', '=', self.id,
                    'account.invoice.line'),
                ('mx_cfdi_state', '=', 'to_global'),
                ])
        credits = [c for c in credits if c._mx_origin_invoices() == [self]]
        for invoice in credits:
            invoice.mx_global = invoice.mx_cfdi_state = None
        cls.save(credits)
        self.mx_global = self.mx_cfdi_state = None
        return True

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
    def check_modification(cls, mode, invoices, values=None, external=False):
        pool = Pool()
        Global = pool.get('mx.cfdi.global')
        super().check_modification(
            mode, invoices, values=values, external=external)
        if mode == 'write' and external and 'mx_global' in values:
            globales = {i.mx_global for i in invoices if i.mx_global}
            if values['mx_global']:
                globales.add(Global(values['mx_global']))
            for globale in globales:
                if not globale.is_open:
                    raise AccessError(gettext(
                            'account_invoice_mx_cfdi.msg_global_modify',
                            globale=globale.rec_name))

    @classmethod
    def copy(cls, invoices, default=None):
        default = default.copy() if default is not None else {}
        for name in [
                *CFDI_FIELDS, 'mx_cancel_uuid_sustitucion', 'mx_pagos',
                'mx_global']:
            default.setdefault(name, None)
        return super().copy(invoices, default=default)


class InvoiceLine(metaclass=PoolMeta):
    __name__ = 'account.invoice.line'

    _mx_states = {
        'invisible': (
            (Eval('type') != 'line') | (Eval('invoice_type') == 'in')),
        'readonly': Eval('invoice_state') != 'draft',
        }
    mx_precio_lista = Monetary(
        "Price before Discount", currency='currency', digits=price_digits,
        states=_mx_states,
        help="The CFDI shows as discount the difference with the unit price.\n"
        "Leave empty if there is no discount.")
    mx_descuento = fields.Function(fields.Numeric(
            "Discount", digits=(None, 4), states=_mx_states),
        'on_change_with_mx_descuento', setter='set_mx_descuento')
    del _mx_states

    @fields.depends('unit_price', 'mx_precio_lista')
    def on_change_with_mx_descuento(self, name=None):
        if self.unit_price is None or not self.mx_precio_lista:
            return None
        rate = 1 - self.unit_price / self.mx_precio_lista
        return rate.quantize(Decimal('0.0001'))

    @fields.depends(
        'mx_precio_lista', 'mx_descuento', 'unit_price',
        methods=['on_change_with_amount'])
    def on_change_mx_descuento(self):
        if self.mx_descuento is None:
            return
        if self.mx_precio_lista is None:
            self.mx_precio_lista = self.unit_price
        if self.mx_precio_lista is not None:
            self.unit_price = round_price(
                self.mx_precio_lista * (1 - self.mx_descuento))
            self.amount = self.on_change_with_amount()

    @classmethod
    def set_mx_descuento(cls, lines, name, value):
        pass

    def _credit(self):
        line = super()._credit()
        line.mx_precio_lista = self.mx_precio_lista
        return line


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
