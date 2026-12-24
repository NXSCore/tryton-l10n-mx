# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction

from . import cfdi
from .catalogs import CFDI_STATE, MOTIVO_CANCELACION
from .exceptions import CFDIError
from .pac import PACError, PACRejected

PUBLICO_GENERAL_RFC = 'XAXX010101000'
EXTRANJERO_RFC = 'XEXX010101000'


def sat_code(catalog, code):
    "Id del registro del catálogo SAT o None si no está cargado"
    SATCode = Pool().get('mx.sat.code')
    record = SATCode.get(catalog, code)
    return record.id if record else None


class Invoice(metaclass=PoolMeta):
    __name__ = 'account.invoice'

    mx_is_cfdi = fields.Function(
        fields.Boolean("Es CFDI"), 'on_change_with_mx_is_cfdi')
    _mx_states = {
        'invisible': ~Eval('mx_is_cfdi'),
        'readonly': Eval('state').in_(['posted', 'paid', 'cancelled']),
        'required': Bool(Eval('mx_is_cfdi')) & (Eval('state') != 'draft'),
        }
    mx_uso_cfdi = fields.Many2One(
        'mx.sat.code', "Uso CFDI", ondelete='RESTRICT', states=_mx_states,
        domain=[('catalog', '=', 'c_UsoCFDI')])
    mx_forma_pago = fields.Many2One(
        'mx.sat.code', "Forma de Pago", ondelete='RESTRICT',
        states=_mx_states, domain=[('catalog', '=', 'c_FormaPago')])
    mx_metodo_pago = fields.Many2One(
        'mx.sat.code', "Método de Pago", ondelete='RESTRICT',
        states=_mx_states, domain=[('catalog', '=', 'c_MetodoPago')])
    mx_receptor_publico = fields.Function(
        fields.Boolean("Público en general"),
        'on_change_with_mx_receptor_publico')
    mx_periodicidad = fields.Many2One(
        'mx.sat.code', "Periodicidad", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Periodicidad')],
        states={
            'invisible': ~Eval('mx_receptor_publico'),
            'readonly': _mx_states['readonly'],
            },
        help="Periodo que ampara la factura global. Para una sola venta use "
        "Diario.")
    del _mx_states
    mx_cfdi_state = fields.Selection(
        CFDI_STATE, "Estado CFDI", readonly=True)
    mx_cfdi_error = fields.Text(
        "Mensaje del PAC", readonly=True,
        states={'invisible': ~Eval('mx_cfdi_error')})
    # Se guarda antes de llamar al PAC: si se pierde la respuesta, reenviar
    # exactamente el mismo XML recupera el timbre en lugar de crear otro.
    mx_cfdi_signed = fields.Binary("XML sellado sin timbrar", readonly=True)
    mx_cfdi_uuid = fields.Char("Folio Fiscal (UUID)", readonly=True)
    mx_cfdi_date = fields.Char("Fecha de Timbrado", readonly=True)
    mx_cfdi_xml = fields.Binary(
        "XML CFDI", readonly=True, filename='mx_cfdi_filename')
    mx_cfdi_filename = fields.Function(
        fields.Char("Nombre XML"), 'get_mx_cfdi_filename')
    mx_cancel_motivo = fields.Selection(
        MOTIVO_CANCELACION, "Motivo de Cancelación",
        states={
            'invisible': ~Eval('mx_cfdi_uuid'),
            'readonly': Eval('mx_cfdi_state') != 'stamped',
            })
    mx_cancel_uuid_sustitucion = fields.Char(
        "UUID que sustituye",
        states={
            'invisible': Eval('mx_cancel_motivo') != '01',
            'required': Eval('mx_cancel_motivo') == '01',
            'readonly': Eval('mx_cfdi_state') != 'stamped',
            })

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._check_modify_exclude |= {
            'mx_cfdi_state', 'mx_cfdi_uuid', 'mx_cfdi_date', 'mx_cfdi_xml',
            'mx_cfdi_error', 'mx_cfdi_signed',
            'mx_cancel_motivo', 'mx_cancel_uuid_sustitucion'}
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

    def get_mx_cfdi_filename(self, name):
        if self.mx_cfdi_uuid:
            return '%s.xml' % self.mx_cfdi_uuid

    # -----------------------------------------------------------------
    # Construcción del comprobante
    # -----------------------------------------------------------------
    def _mx_fecha(self):
        tz = ZoneInfo(self.company.timezone or 'America/Mexico_City')
        now = dt.datetime.now(tz).replace(microsecond=0, tzinfo=None)
        if self.invoice_date and self.invoice_date < now.date():
            # El SAT acepta hasta 72 h de antigüedad
            fecha = dt.datetime.combine(self.invoice_date, dt.time(23, 59))
            if now - fecha > dt.timedelta(hours=72):
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_fecha_72h',
                        invoice=self.rec_name))
            return fecha.strftime('%Y-%m-%dT%H:%M:%S')
        return now.strftime('%Y-%m-%dT%H:%M:%S')

    def _mx_check_vigente(self, record, label):
        "Valida que la clave del catálogo SAT esté vigente"
        if not record.is_valid(self.invoice_date):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_sat_code_invalid',
                    invoice=self.rec_name, field=label,
                    code=record.rec_name))
        return record.code

    def _mx_receptor(self):
        pool = Pool()
        CodigoPostal = pool.get('mx.sat.codigo_postal')
        rfc = self.party.mx_rfc
        receptor = self.party.mx_receptor
        address = self.invoice_address
        if receptor:
            values = {
                'receptor_domicilio_fiscal': (
                    self.company.mx_lugar_expedicion.code),
                'receptor_regimen': '616',
                'uso_cfdi': 'S01',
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
                    persona="física" if persona == 'fisica' else "moral"))
        uso = self.mx_uso_cfdi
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
                regimen, "Régimen Fiscal"),
            'uso_cfdi': self._mx_check_vigente(uso, "Uso CFDI"),
            }

    def _mx_informacion_global(self):
        "Periodo de la factura a público en general (c_Periodicidad, c_Meses)"
        date = self.invoice_date
        periodicidad = (
            self.mx_periodicidad.code if self.mx_periodicidad else '01')
        if periodicidad == '05':  # Bimestral: claves 13 a 18
            meses = 12 + (date.month + 1) // 2
        else:
            meses = date.month
        return {
            'global_periodicidad': periodicidad,
            'global_meses': '%02d' % meses,
            'global_anio': date.year,
            }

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
                    if not tax.mx_impuesto:
                        raise CFDIError(gettext(
                                'account_invoice_mx_cfdi.msg_tax_impuesto',
                                tax=tax.rec_name))
                    retencion = row['amount'] < 0 or (tax.rate or 0) < 0
                    if tax.type == 'fixed':
                        factor, tasa = 'Cuota', abs(tax.amount or 0)
                    else:
                        factor, tasa = tax.mx_tipo_factor or 'Tasa', abs(
                            tax.rate or 0)
                    impuestos.append(cfdi.Tax(
                            impuesto=tax.mx_impuesto.code,
                            tipo_factor=factor,
                            tasa=tasa,
                            base=abs(row['base']),
                            importe=abs(row['amount']),
                            retencion=retencion))
                if self.party.mx_receptor == 'publico':
                    # Guía de la factura global: claves genéricas y el folio
                    # de la venta como identificación
                    prodserv, descripcion = (
                        ('01010101', "Venta") if sign > 0
                        else ('84111506', "Devolución"))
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
                            prodserv, "Clave Producto/Servicio"),
                        no_identificacion=product.code if product else None,
                        cantidad=quantity,
                        clave_unidad=self._mx_check_vigente(
                            unidad, "Clave Unidad"),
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
        forma = self._mx_check_vigente(self.mx_forma_pago, "Forma de Pago")
        comprobante = cfdi.Comprobante(
            emisor_rfc=emisor_rfc,
            emisor_nombre=company.party.name.upper(),
            emisor_regimen=self._mx_check_vigente(
                company.mx_regimen_fiscal, "Régimen Fiscal del emisor"),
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
            comprobante.tipo_relacion = '01'  # Nota de crédito
            comprobante.uuids_relacionados = related
        total = cfdi.totals(comprobante)['total']
        if total != abs(self.total_amount):
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_total_mismatch',
                    invoice=self.rec_name, cfdi=total,
                    total=abs(self.total_amount)))
        return comprobante

    def mx_build_signed_xml(self):
        csd = self.company.mx_get_csd()
        root = cfdi.build(self.mx_get_comprobante(), csd)
        cfdi.sign(root, csd, self.company.mx_cadena_xslt or None)
        return cfdi.to_bytes(root)

    # -----------------------------------------------------------------
    # Timbrado y cancelación
    # -----------------------------------------------------------------
    @classmethod
    def _mx_prepare_stamp(cls, invoices):
        """Sella las facturas y encola su timbrado.

        El PAC se llama en otra transacción, después de confirmar esta: un
        timbre no se puede deshacer con un rollback.
        """
        for invoice in invoices:
            if not invoice.mx_cfdi_signed:
                invoice.mx_cfdi_signed = invoice.mx_build_signed_xml()
            invoice.mx_cfdi_state = 'to_stamp'
            invoice.mx_cfdi_error = None
        cls.save(invoices)
        for invoice in invoices:
            cls.__queue__._mx_stamp([invoice])

    @classmethod
    @ModelView.button
    def mx_stamp(cls, invoices):
        cls._mx_prepare_stamp([
                i for i in invoices
                if i.mx_is_cfdi and not i.mx_cfdi_uuid
                and i.state in {'posted', 'paid'}])

    @classmethod
    def _mx_stamp(cls, invoices):
        "Timbra facturas ya selladas; no lanza los errores del PAC"
        cls.lock(invoices)
        for invoice in cls.browse(invoices):
            if invoice.mx_cfdi_state != 'to_stamp' or invoice.mx_cfdi_uuid:
                continue
            signed = bytes(invoice.mx_cfdi_signed)
            try:
                stamped = invoice.company.mx_get_pac().stamp(signed)
                tfd = cfdi.read_tfd(stamped)
                if not tfd or tfd['SelloCFD'] != cfdi.read_sello(signed):
                    raise PACError(
                        "El timbre recibido no corresponde al comprobante")
            except PACRejected as error:
                # Se corrige el dato y se vuelve a sellar con el botón
                invoice.mx_cfdi_state = 'error'
                invoice.mx_cfdi_error = str(error)
                invoice.mx_cfdi_signed = None
            except (PACError, CFDIError) as error:
                # Temporal: la tarea programada reenvía el mismo XML
                invoice.mx_cfdi_error = str(error)
            else:
                invoice.mx_cfdi_xml = stamped
                invoice.mx_cfdi_uuid = tfd['UUID']
                invoice.mx_cfdi_date = tfd['FechaTimbrado']
                invoice.mx_cfdi_state = 'stamped'
                invoice.mx_cfdi_error = None
                invoice.mx_cfdi_signed = None
            invoice.save()

    @classmethod
    def mx_cron(cls):
        "Tarea programada: reintenta timbres y consulta cancelaciones"
        for invoice in cls.search([('mx_cfdi_state', '=', 'to_stamp')]):
            cls.__queue__._mx_stamp([invoice])
        for invoice in cls.search([('mx_cfdi_state', '=', 'cancel_pending')]):
            cls.__queue__._mx_check_cancel([invoice])

    @classmethod
    def _post(cls, invoices):
        # `process` vuelve a llamar a _post con facturas ya contabilizadas
        to_stamp = [
            i for i in invoices
            if i.mx_is_cfdi and not i.mx_cfdi_state
            and (not i.move or i.move.state != 'posted')]
        super()._post(invoices)
        cls._mx_prepare_stamp(to_stamp)

    def _mx_cancel_sat(self):
        "Pide la cancelación y devuelve su estatus"
        if not self.company.cancel_invoice_out:
            # El mismo control de account_invoice, pero antes de llamar al PAC
            raise AccessError(gettext(
                    'account_invoice.msg_invoice_customer_cancel_move',
                    invoice=self.rec_name))
        if not self.mx_cancel_motivo:
            raise AccessError(gettext(
                    'account_invoice_mx_cfdi.msg_cancel_motivo',
                    invoice=self.rec_name))
        try:
            result = self.company.mx_get_pac().cancel(
                self.company.mx_get_csd(), self.mx_cfdi_uuid,
                self.company.party.mx_rfc, self.mx_cancel_motivo,
                self.mx_cancel_uuid_sustitucion)
        except PACError as error:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pac_error',
                    invoice=self.rec_name, error=str(error))) from error
        return result if result == 'cancelled' else self._mx_sat_status()

    def _mx_set_cancel_status(self, status):
        self.mx_cfdi_error = None
        if status == 'cancelled':
            self.mx_cfdi_state = 'cancelled'
        elif status in {'rejected', 'not_cancelable'}:
            self.mx_cfdi_state = 'stamped'
            self.mx_cfdi_error = gettext(
                'account_invoice_mx_cfdi.msg_cancel_%s' % status)
        else:
            # Falta que el receptor acepte: la factura sigue vigente en
            # Tryton hasta que el SAT confirme
            self.mx_cfdi_state = 'cancel_pending'

    def _mx_sat_status(self):
        root = cfdi.parse(bytes(self.mx_cfdi_xml))
        try:
            return self.company.mx_get_pac().status(
                self.mx_cfdi_uuid,
                root.find('{*}Emisor').get('Rfc'),
                root.find('{*}Receptor').get('Rfc'),
                root.get('Total'))
        except PACError:
            return 'unknown'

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
            # Con cancel_move la canceló una nota de crédito con reembolso:
            # el CFDI de ingreso sigue vigente y el de egreso lo relaciona.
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
        "Consulta en el SAT las cancelaciones pendientes"
        cancelled = []
        for invoice in invoices:
            if invoice.mx_cfdi_state != 'cancel_pending':
                continue
            status = invoice._mx_sat_status()
            invoice._mx_set_cancel_status(status)
            if status == 'cancelled':
                cancelled.append(invoice)
        cls.save(invoices)
        with Transaction().set_context(_skip_warnings=True):
            super().cancel(cancelled)

    def _credit(self, **values):
        credit = super()._credit(**values)
        # Devoluciones, descuentos o bonificaciones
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
        for name in ['mx_cfdi_state', 'mx_cfdi_uuid', 'mx_cfdi_date',
                'mx_cfdi_xml', 'mx_cfdi_error', 'mx_cfdi_signed',
                'mx_cancel_motivo',
                'mx_cancel_uuid_sustitucion']:
            default.setdefault(name, None)
        return super().copy(invoices, default=default)
