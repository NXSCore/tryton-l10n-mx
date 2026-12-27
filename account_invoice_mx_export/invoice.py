# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import re
from decimal import Decimal

from trytond.i18n import gettext
from trytond.model import fields
from trytond.modules.account_invoice_mx_cfdi.cfdi import SIX, money
from trytond.modules.account_invoice_mx_cfdi.invoice import sat_code
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction

from . import cce
from .catalogs import (
    CODIGO_POSTAL, ESTADO, INCOTERM, REGISTRO_TRIBUTARIO, UNION_EUROPEA)
from .exceptions import ExportError

EXPORT_FIELDS = [
    'mx_exportacion', 'mx_incoterm', 'mx_destinatario',
    'mx_certificado_origen', 'mx_exportador_confiable', 'mx_observaciones']


class Invoice(metaclass=PoolMeta):
    __name__ = 'account.invoice'

    mx_exportacion = fields.Many2One(
        'mx.sat.code', "Export", ondelete='RESTRICT',
        domain=[('catalog', '=', 'c_Exportacion')],
        states={
            'invisible': ~Eval('mx_is_cfdi'),
            'readonly': Eval('state').in_(['posted', 'paid', 'cancelled']),
            },
        help='Use "02" to sell goods with a definitive export: the CFDI '
        "includes the foreign trade complement.")
    mx_comercio_exterior = fields.Function(
        fields.Boolean("Foreign Trade"),
        'on_change_with_mx_comercio_exterior')
    _mx_states = {
        'readonly': Eval('state').in_(['posted', 'paid', 'cancelled']),
        }
    mx_incoterm = fields.Selection(
        INCOTERM, "Incoterm", sort=False,
        states={
            'readonly': _mx_states['readonly'],
            'required': (
                Bool(Eval('mx_comercio_exterior'))
                & (Eval('state') != 'draft')),
            })
    mx_destinatario = fields.Many2One(
        'party.address', "Consignee", ondelete='RESTRICT', states=_mx_states,
        help="The address where the goods are sent, if it is not the one of "
        "the invoice.")
    mx_certificado_origen = fields.Char(
        "Certificate of Origin", size=40, states=_mx_states,
        help="Its number, or the UUID of the CFDI with which it was paid.\n"
        "Leave empty if there is none.")
    mx_exportador_confiable = fields.Char(
        "Trusted Exporter Number", size=50, states=_mx_states,
        help="Only for the European Union.")
    mx_observaciones = fields.Char(
        "Remarks", size=300, states=_mx_states)
    del _mx_states

    @classmethod
    def view_attributes(cls):
        return super().view_attributes() + [
            ('/form/notebook/page[@id="mx_comercio_exterior"]', 'states', {
                    'invisible': ~Eval('mx_comercio_exterior', False),
                    }),
            ]

    @classmethod
    def default_mx_exportacion(cls):
        return sat_code('c_Exportacion', '01')

    @fields.depends('mx_exportacion', methods=['on_change_with_mx_is_cfdi'])
    def on_change_with_mx_comercio_exterior(self, name=None):
        return bool(
            self.on_change_with_mx_is_cfdi()
            and self.mx_exportacion and self.mx_exportacion.code == '02')

    def _credit(self, **values):
        credit = super()._credit(**values)
        for name in EXPORT_FIELDS:
            setattr(credit, name, getattr(self, name))
        return credit

    def _mx_is_to_group(self):
        # The global invoice does not admit the complement
        return super()._mx_is_to_group() and not self.mx_comercio_exterior

    def _mx_receptor(self, uso=None):
        values = super()._mx_receptor(uso)
        if values.get('num_reg_id_trib'):
            values['num_reg_id_trib'] = self._mx_registro_tributario(
                values['num_reg_id_trib'], values['residencia_fiscal'])
        return values

    @classmethod
    def _mx_registro_tributario(cls, code, country):
        "The SAT does not admit the punctuation of some countries"
        if pattern := REGISTRO_TRIBUTARIO.get(country):
            compact = re.sub(r'[\W_]', '', code)
            # The business number of Canada can have a program account
            for value in [compact, compact[:9]]:
                if pattern.fullmatch(value):
                    return value
        return code

    def mx_get_comprobante(self):
        comprobante = super().mx_get_comprobante()
        if self.mx_exportacion:
            comprobante.exportacion = self._mx_check_vigente(
                self.mx_exportacion, self, 'mx_exportacion')
        if self.mx_comercio_exterior:
            comprobante.complementos.append(
                self._mx_get_comercio_exterior(comprobante))
        return comprobante

    # -----------------------------------------------------------------
    # Foreign trade complement
    # -----------------------------------------------------------------
    def _mx_export_error(self, message, **values):
        return ExportError(gettext(
                'account_invoice_mx_export.' + message,
                invoice=self.rec_name, **values))

    def _mx_get_comercio_exterior(self, comprobante):
        party, company = self.party, self.company
        if party.mx_receptor == 'publico':
            raise self._mx_export_error('msg_export_public')
        if not self.mx_incoterm:
            raise self._mx_export_error('msg_export_incoterm')
        receptor = self._mx_domicilio(self.invoice_address, party)
        registro = None
        if party.mx_receptor:
            registro = comprobante.num_reg_id_trib
            if not registro:
                raise self._mx_export_error(
                    'msg_export_tax_identifier', party=party.rec_name)
            self._mx_check_registro(registro, receptor.pais, party)
        curp = None
        if company.party.mx_persona == 'fisica':
            curp = company.mx_curp
            if not curp:
                raise self._mx_export_error(
                    'msg_export_curp', company=company.rec_name)
        destinatario = self._mx_get_destinatario()
        if (certificado := self.mx_certificado_origen):
            if len(certificado) < 6:
                raise self._mx_export_error('msg_export_certificate')
        if self.mx_exportador_confiable:
            countries = {receptor.pais}
            if destinatario:
                countries.add(destinatario.domicilio.pais)
            if not countries & UNION_EUROPEA:
                raise self._mx_export_error('msg_export_trusted')
        rate = self._mx_tipo_cambio_usd()
        return cce.ComercioExterior(
            emisor=self._mx_domicilio(
                company.party.address_get('invoice'), company.party),
            curp=curp,
            receptor=receptor,
            num_reg_id_trib=registro,
            destinatario=destinatario,
            incoterm=self.mx_incoterm,
            num_certificado_origen=certificado,
            num_exportador_confiable=self.mx_exportador_confiable,
            observaciones=self.mx_observaciones,
            tipo_cambio_usd=rate,
            mercancias=self._mx_mercancias(
                comprobante, rate))

    def _mx_check_registro(self, registro, country, party):
        pattern = REGISTRO_TRIBUTARIO.get(country)
        if (not 6 <= len(registro) <= 40
                or pattern and not pattern.fullmatch(registro)):
            raise self._mx_export_error(
                'msg_export_tax_identifier_format', party=party.rec_name,
                code=registro)

    def _mx_get_destinatario(self):
        address = self.mx_destinatario
        if not address or address == self.invoice_address:
            return
        party = address.party
        domicilio = self._mx_domicilio(address, party)
        registro = None
        if domicilio.pais != 'MEX':
            for identifier in party.identifiers:
                if identifier.type != 'mx_vat':
                    registro = self._mx_registro_tributario(
                        identifier.code, domicilio.pais)
                    self._mx_check_registro(registro, domicilio.pais, party)
                    break
        return cce.Destinatario(
            nombre=address.party_name or party.name,
            domicilio=domicilio,
            num_reg_id_trib=registro)

    def _mx_domicilio(self, address, party):
        pool = Pool()
        CodigoPostal = pool.get('mx.sat.codigo_postal')
        SATCode = pool.get('mx.sat.code')

        def error(message):
            return self._mx_export_error(
                message, party=party.rec_name,
                address=address.rec_name if address else '-')

        country = calle = numero = interior = None
        if address:
            country = address.country.code3 if address.country else None
            if address.street_name:
                calle = address.street_name
                numero = address.building_number
                interior = ' '.join(filter(None, [
                            address.floor_number, address.unit_number,
                            address.room_number]))
            else:
                calle = address.street_single_line
        postal_code = (address.postal_code or '').strip() if address else ''
        if not (country and calle and postal_code):
            raise error('msg_export_address')
        values = {
            'calle': calle,
            'numero_exterior': numero,
            'numero_interior': interior,
            'pais': country,
            'codigo_postal': postal_code,
            }
        if country == 'MEX':
            # The SAT checks that they match
            postal_codes = CodigoPostal.search(
                [('code', '=', postal_code)], limit=1)
            if not postal_codes:
                raise error('msg_export_address_postal_code')
            postal_code, = postal_codes
            return cce.Domicilio(
                estado=postal_code.estado,
                municipio=postal_code.municipio,
                localidad=postal_code.localidad,
                **values)
        pattern = CODIGO_POSTAL.get(country)
        if pattern and not pattern.fullmatch(postal_code):
            raise error('msg_export_address_postal_code')
        subdivision = address.subdivision
        states = {s.code for s in SATCode.search([
                    ('catalog', '=', 'c_Estado'),
                    ('parent', '=', country),
                    ])}
        if states:
            code = subdivision.code if subdivision else ''
            estado = ESTADO.get(code, code.split('-', 1)[-1])
            if estado not in states:
                raise error('msg_export_address_state')
        else:
            estado = subdivision.name if subdivision else address.city
            if not estado:
                raise error('msg_export_address_state')
        return cce.Domicilio(estado=estado, municipio=address.city, **values)

    def _mx_tipo_cambio_usd(self):
        "Pesos per dollar at the date of the invoice"
        pool = Pool()
        Currency = pool.get('currency.currency')
        with Transaction().set_context(date=self.currency_date):
            currencies = {
                c.code: c for c in Currency.search([
                        ('code', 'in', ['MXN', 'USD'])])}
            usd, mxn = currencies.get('USD'), currencies.get('MXN')
            if not usd or not usd.rate or not mxn or not mxn.rate:
                raise self._mx_export_error('msg_export_rate')
            return money(
                Currency.compute(usd, Decimal(1), mxn, round=False), SIX)

    def _mx_mercancias(self, comprobante, rate):
        "The goods, with their value before discounts as checked by the SAT"
        sign = -1 if self.total_amount < 0 else 1
        to_pesos = (
            money(comprobante.tipo_cambio, SIX) if comprobante.tipo_cambio
            else Decimal(1))
        mercancias = []
        for line in self.lines:
            if line.type != 'line':
                continue
            concepto = self._mx_concepto(line, sign)
            if concepto.neto < 0:
                # It is a discount of the other lines
                continue
            code = line.product.code if line.product else None
            if not code:
                raise self._mx_export_error(
                    'msg_export_line_code', line=line.rec_name)
            valor = money(concepto.importe * to_pesos / rate)
            values = {
                'no_identificacion': code,
                'valor': valor,
                }
            if line.unit.mx_clave_unidad.code == 'E48':
                mercancias.append(cce.Mercancia(
                        unidad=cce.SERVICIO, cantidad=concepto.cantidad,
                        **values))
                continue
            template = line.product.template
            fraccion = template.mx_fraccion
            if not fraccion:
                raise self._mx_export_error(
                    'msg_export_line_fraccion', line=line.rec_name)
            self._mx_check_vigente(fraccion, template, 'mx_fraccion')
            cantidad = line.mx_cantidad_aduana
            if cantidad is None:
                cantidad = template.mx_cantidad_aduana(
                    line.quantity, line.unit)
            if not cantidad:
                raise self._mx_export_error(
                    'msg_export_line_quantity', line=line.rec_name,
                    unit=fraccion.unidad_string or '-')
            cantidad = money(abs(cantidad), cce.THREE)
            if not cantidad or not valor:
                raise self._mx_export_error(
                    'msg_export_line_zero', line=line.rec_name)
            mercancias.append(cce.Mercancia(
                    unidad=fraccion.unidad, cantidad=cantidad,
                    fraccion=fraccion.code, **values))
        return cce.group(mercancias)


class InvoiceLine(metaclass=PoolMeta):
    __name__ = 'account.invoice.line'

    mx_comercio_exterior = fields.Function(
        fields.Boolean("Foreign Trade"),
        'on_change_with_mx_comercio_exterior')
    mx_cantidad_aduana = fields.Numeric(
        "Customs Quantity", digits=(None, 3),
        states={
            'invisible': (
                (Eval('type') != 'line') | ~Eval('mx_comercio_exterior')),
            'readonly': Eval('invoice_state') != 'draft',
            },
        help="In the unit of the tariff code, e.g. the net weight in "
        "kilograms.\nLeave empty to compute it from the product.")

    @fields.depends('invoice', '_parent_invoice.mx_comercio_exterior')
    def on_change_with_mx_comercio_exterior(self, name=None):
        return bool(self.invoice and self.invoice.mx_comercio_exterior)

    def _credit(self):
        line = super()._credit()
        if self.mx_cantidad_aduana is not None:
            line.mx_cantidad_aduana = self.mx_cantidad_aduana
        return line
