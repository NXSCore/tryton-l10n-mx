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
from .pac import PACError

PUBLICO_GENERAL_RFC = 'XAXX010101000'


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
    del _mx_states
    mx_cfdi_state = fields.Selection(
        CFDI_STATE, "Estado CFDI", readonly=True)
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
            'mx_cancel_motivo', 'mx_cancel_uuid_sustitucion'}
        cls._buttons.update({
                'mx_stamp': {
                    'invisible': (
                        ~Eval('mx_is_cfdi')
                        | (Eval('state') != 'posted')
                        | Bool(Eval('mx_cfdi_uuid'))),
                    'depends': ['mx_is_cfdi', 'state', 'mx_cfdi_uuid'],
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

    @fields.depends('type', 'company')
    def on_change_with_mx_is_cfdi(self, name=None):
        return bool(
            self.type == 'out' and self.company
            and self.company.mx_cfdi_enabled)

    @fields.depends('party')
    def on_change_party(self):
        super().on_change_party()
        if self.party:
            if not self.party.mx_rfc:
                # Público en general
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
        if not rfc or rfc == PUBLICO_GENERAL_RFC:
            return {
                'receptor_rfc': PUBLICO_GENERAL_RFC,
                'receptor_nombre': 'PUBLICO EN GENERAL',
                'receptor_domicilio_fiscal': (
                    self.company.mx_lugar_expedicion.code),
                'receptor_regimen': '616',
                'uso_cfdi': 'S01',
                }
        address = self.invoice_address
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
            if (origin and origin.__name__ == 'account.invoice.line'
                    and origin.invoice.mx_cfdi_uuid):
                uuids.add(origin.invoice.mx_cfdi_uuid)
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
    @ModelView.button
    def mx_stamp(cls, invoices):
        for invoice in invoices:
            if (not invoice.mx_is_cfdi or invoice.mx_cfdi_uuid
                    or invoice.state not in {'posted', 'paid'}):
                continue
            xml = invoice.mx_build_signed_xml()
            try:
                stamped = invoice.company.mx_get_pac().stamp(xml)
            except PACError as e:
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_pac_error',
                        invoice=invoice.rec_name, error=str(e))) from e
            tfd = cfdi.read_tfd(stamped)
            invoice.mx_cfdi_xml = stamped
            invoice.mx_cfdi_uuid = tfd['UUID']
            invoice.mx_cfdi_date = tfd['FechaTimbrado']
            invoice.mx_cfdi_state = 'stamped'
        cls.save(invoices)

    @classmethod
    def _post(cls, invoices):
        super()._post(invoices)
        cls.mx_stamp([i for i in invoices if i.mx_is_cfdi])

    @classmethod
    def cancel(cls, invoices):
        for invoice in invoices:
            if invoice.mx_cfdi_state != 'stamped':
                continue
            if invoice.cancel_move:
                # Cancelada en Tryton por una nota de crédito con reembolso:
                # el CFDI de ingreso sigue vigente y el CFDI de egreso lo
                # relaciona, no se cancela ante el SAT.
                continue
            if not invoice.mx_cancel_motivo:
                raise AccessError(gettext(
                        'account_invoice_mx_cfdi.msg_cancel_motivo',
                        invoice=invoice.rec_name))
            try:
                result = invoice.company.mx_get_pac().cancel(
                    invoice.mx_cfdi_uuid, invoice.company.party.mx_rfc,
                    invoice.mx_cancel_motivo,
                    invoice.mx_cancel_uuid_sustitucion)
            except PACError as e:
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_pac_error',
                        invoice=invoice.rec_name, error=str(e))) from e
            if result != 'cancelled':
                # Requiere aceptación del receptor: no se cancela en Tryton
                # hasta que el SAT confirme (consultar estatus después).
                raise CFDIError(gettext(
                        'account_invoice_mx_cfdi.msg_cancel_pending',
                        invoice=invoice.rec_name))
            invoice.mx_cfdi_state = 'cancelled'
        cls.save(invoices)
        super().cancel(invoices)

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
                'mx_cfdi_xml', 'mx_cancel_motivo',
                'mx_cancel_uuid_sustitucion']:
            default.setdefault(name, None)
        return super().copy(invoices, default=default)
