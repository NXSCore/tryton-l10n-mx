# This file is part of account_mx.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""DIOT: informative return of the operations with suppliers.

It is made from the taxes paid, which already have the date of each payment.
"""
import calendar
import datetime as dt
from decimal import Decimal

from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.model.exceptions import ValidationError
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction
from trytond.wizard import Button, StateTransition, StateView, Wizard

from . import diot_txt

MESES = (
    "January February March April May June July August September October "
    "November December").split()
CONCEPTOS = [
    (None, ""),
    ('iva16', "VAT 16%"),
    ('norte', "VAT Northern Border Region"),
    ('sur', "VAT Southern Border Region"),
    ('importacion_bienes', "VAT on Import of Tangible Goods"),
    ('importacion_servicios', "VAT on Import of Intangibles and Services"),
    ('retenido', "VAT Withheld"),
    ('importacion_exenta', "Exempt Import"),
    ('exento', "Exempt"),
    ('cero', "VAT 0%"),
    ('no_objeto', "Not Subject to VAT"),
    ('no_objeto_extranjero',
        "Not Subject to VAT, without Establishment in Mexico"),
    ]
ACREDITAMIENTOS = [
    ('gravadas', "Creditable"),
    ('proporcion', "Creditable in Proportion"),
    ('requisitos', "Not Creditable: Requirements not Met"),
    ('exentas', "Not Creditable: Exempt Activities"),
    ('no_objeto', "Not Creditable: Activities not Subject to VAT"),
    ]
OPERACIONES = [
    (None, ""),
    ('02', "02 - Sale of Goods"),
    ('03', "03 - Professional Services"),
    ('06', "06 - Lease of Goods"),
    ('07', "07 - Import of Goods or Services"),
    ('08', "08 - Import by Virtual Transfer"),
    ('85', "85 - Others"),
    ('87', "87 - Global Operations"),
    ]
TERCEROS = [
    (diot_txt.NACIONAL, "National"),
    (diot_txt.EXTRANJERO, "Foreign"),
    (diot_txt.GLOBAL, "Global"),
    ]


class DiotError(ValidationError):
    pass


class TaxTemplate(metaclass=PoolMeta):
    __name__ = 'account.tax.template'
    mx_diot = fields.Selection(CONCEPTOS, "DIOT Concept", sort=False)

    def _get_tax_value(self, tax=None):
        values = super()._get_tax_value(tax=tax)
        # Each company may change it, for example for the southern border
        if self.mx_diot and not (tax and tax.mx_diot):
            values['mx_diot'] = self.mx_diot
        return values


class Tax(metaclass=PoolMeta):
    __name__ = 'account.tax'
    mx_diot = fields.Selection(
        CONCEPTOS, "DIOT Concept", sort=False,
        help="Where the tax is reported on the DIOT when the supplier is "
        "paid. Leave empty to not report it.")
    mx_diot_acreditamiento = fields.Selection(
        ACREDITAMIENTOS, "VAT Crediting (DIOT)", sort=False, required=True,
        states={
            'invisible': ~Eval('mx_diot').in_(diot_txt.GRAVADOS),
            })

    @classmethod
    def default_mx_diot_acreditamiento(cls):
        return 'gravadas'


class Party(metaclass=PoolMeta):
    __name__ = 'party.party'
    mx_diot_operacion = fields.Selection(
        OPERACIONES, "Operation Type (DIOT)", sort=False,
        help='The usual operation with the supplier. With "Global '
        'Operations" it is reported together with the others of that type.')


class Invoice(metaclass=PoolMeta):
    __name__ = 'account.invoice'
    mx_diot_operacion = fields.Selection(
        OPERACIONES, "Operation Type (DIOT)", sort=False,
        states={
            'invisible': Eval('type') != 'in',
            },
        help="Leave empty to use that of the supplier.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # It can be filled in after posting
        cls._check_modify_exclude.add('mx_diot_operacion')


class DiotStart(ModelView):
    __name__ = 'account.mx.diot.start'
    __string__ = "DIOT"
    company = fields.Many2One(
        'company.company', "Company", required=True, readonly=True)
    anio = fields.Integer(
        "Year", required=True,
        domain=[('anio', '>=', 2025), ('anio', '<=', 2099)])
    mes = fields.Selection(
        [(str(i), "%02d - %s" % (i, name))
            for i, name in enumerate(MESES, 1)],
        "Month", required=True, sort=False)
    proporcion = fields.Numeric(
        "Crediting Proportion", digits=(1, 4),
        domain=['OR',
            ('proporcion', '=', None),
            [('proporcion', '>=', 0), ('proporcion', '<=', 1)],
            ],
        help="From 0 to 1. It is only required if the period has taxes "
        "creditable in proportion.")

    @classmethod
    def default_company(cls):
        return Transaction().context.get('company')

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


class DiotRow(ModelView):
    __name__ = 'account.mx.diot.row'
    __string__ = "DIOT Supplier"
    tercero = fields.Char("Supplier", readonly=True)
    identificador = fields.Char("Tax Identifier", readonly=True)
    tipo_tercero = fields.Selection(
        TERCEROS, "Type", readonly=True, sort=False)
    operacion = fields.Selection(
        OPERACIONES, "Operation Type", readonly=True, sort=False)
    valor = fields.Integer("Value with VAT", readonly=True)
    devoluciones = fields.Integer("Returns and Discounts", readonly=True)
    acreditable = fields.Integer("Creditable VAT", readonly=True)
    no_acreditable = fields.Integer("Not Creditable VAT", readonly=True)
    retenido = fields.Integer("VAT Withheld", readonly=True)
    exento = fields.Integer("Exempt", readonly=True)
    cero = fields.Integer("VAT 0%", readonly=True)
    no_objeto = fields.Integer("Not Subject to VAT", readonly=True)


class DiotResult(ModelView):
    __name__ = 'account.mx.diot.result'
    __string__ = "DIOT"
    archivo = fields.Binary("File", readonly=True, filename='nombre')
    nombre = fields.Char("Name", readonly=True)
    renglones = fields.One2Many(
        'account.mx.diot.row', None, "Suppliers", readonly=True)
    avisos = fields.Text(
        "Warnings", readonly=True, states={'invisible': ~Bool(Eval('avisos'))})


class Diot(Wizard):
    __name__ = 'account.mx.diot'
    __string__ = "DIOT"
    start = StateView('account.mx.diot.start',
        'account_mx.diot_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Generate", 'generate', 'tryton-ok', default=True),
            ])
    generate = StateTransition()
    result = StateView('account.mx.diot.result',
        'account_mx.diot_result_view_form', [
            Button("Close", 'end', 'tryton-close', default=True),
            ])

    def transition_generate(self):
        pool = Pool()
        Row = pool.get('account.mx.diot.row')
        company = pool.get('company.company')(
            Transaction().context['company'])
        rfc = company.party.mx_rfc
        if not rfc:
            raise DiotError(gettext(
                    'account_invoice_mx_cfdi.msg_emisor_rfc',
                    company=company.rec_name))
        if company.currency.code != 'MXN':
            raise DiotError(gettext(
                    'account_mx.msg_diot_currency', company=company.rec_name))
        avisos = []
        renglones = self._renglones(
            self._tax_cash(company, self.start.anio, int(self.start.mes)),
            self.start.proporcion, avisos)
        if not renglones:
            raise DiotError(gettext('account_mx.msg_diot_empty'))
        self.result.nombre = 'DIOT_%s_%d%02d.txt' % (
            rfc, self.start.anio, int(self.start.mes))
        self.result.archivo = diot_txt.archivo([r for r, _ in renglones])
        self.result.avisos = '\n'.join(avisos)
        self.result.renglones = [
            Row(
                tercero=nombre,
                identificador=r.rfc or r.id_fiscal,
                tipo_tercero=r.tipo_tercero,
                operacion=r.operacion,
                valor=sum(r.valor.values()),
                devoluciones=sum(r.devoluciones.values()),
                acreditable=sum(r.acreditable.values()),
                no_acreditable=sum(r.no_acreditable.values()),
                retenido=r.otros['retenido'],
                exento=r.otros['exento'] + r.otros['importacion_exenta'],
                cero=r.otros['cero'],
                no_objeto=(
                    r.otros['no_objeto'] + r.otros['no_objeto_extranjero']))
            for r, nombre in renglones]
        return 'result'

    def default_result(self, fields):
        result = {
            'archivo': self.result.archivo,
            'nombre': self.result.nombre,
            'renglones': [r._default_values for r in self.result.renglones],
            'avisos': self.result.avisos,
            }
        # They are not stored in the session
        self.result.archivo = None
        self.result.renglones = []
        return result

    @classmethod
    def _tax_cash(cls, company, anio, mes):
        TaxCash = Pool().get('account.mx.tax_cash')
        last = calendar.monthrange(anio, mes)[1]
        return TaxCash.search([
                ('company', '=', company.id),
                ('date', '>=', dt.date(anio, mes, 1)),
                ('date', '<=', dt.date(anio, mes, last)),
                ('invoice.type', '=', 'in'),
                ('tax.mx_diot', '!=', None),
                ], order=[('date', 'ASC'), ('id', 'ASC')])

    @classmethod
    def _renglones(cls, records, proporcion, avisos):
        "Return [(Renglon, name of the supplier)]"
        renglones, nombres = {}, {}
        problemas, sin_operacion = {}, {}
        for record in records:
            invoice, tax = record.invoice, record.tax
            try:
                datos = cls._tercero(invoice, sin_operacion)
            except DiotError as error:
                problemas[invoice.party, error.message] = None
                continue
            clave = (
                datos['tipo_tercero'], datos['operacion'],
                datos.get('rfc') or invoice.party.id)
            renglon = renglones.get(clave)
            if renglon is None:
                renglon = renglones[clave] = diot_txt.Renglon(**datos)
                nombres[clave] = (
                    gettext('account_mx.msg_diot_global')
                    if datos['tipo_tercero'] == diot_txt.GLOBAL
                    else invoice.party.rec_name)
            concepto = tax.mx_diot
            if concepto == 'retenido':
                renglon.otros[concepto] -= record.amount
            elif concepto in diot_txt.OTROS:
                renglon.otros[concepto] += record.base
            else:
                # The taxes of a credit note are negative
                if record.invoice_tax.base < 0:
                    renglon.devoluciones[concepto] -= record.base
                else:
                    renglon.valor[concepto] += record.base
                trato = tax.mx_diot_acreditamiento
                if trato == 'proporcion' and proporcion is None:
                    raise DiotError(gettext(
                            'account_mx.msg_diot_proportion',
                            tax=tax.rec_name))
                renglon.iva[concepto, trato] += record.amount
        if problemas:
            raise DiotError(gettext(
                    'account_mx.msg_diot_parties',
                    parties=cls._lista(
                        '%s: %s' % (party.rec_name, message)
                        for party, message in problemas)))
        if sin_operacion:
            avisos.append(gettext(
                    'account_mx.msg_diot_no_operation',
                    parties=cls._lista(p.rec_name for p in sin_operacion)))
        result = []
        for clave, renglon in sorted(
                renglones.items(), key=lambda r: (r[0][:2], nombres[r[0]])):
            exceso = renglon.cerrar(proporcion)
            if exceso:
                avisos.append(gettext(
                        'account_mx.msg_diot_excess',
                        party=nombres[clave], amount=exceso))
            if any(renglon.importes):
                result.append((renglon, nombres[clave]))
        return result

    @classmethod
    def _lista(cls, names, limit=20):
        names = list(names)
        lines = ['- ' + n for n in names[:limit]]
        if len(names) > limit:
            lines.append('- …')
        return '\n'.join(lines)

    @classmethod
    def _tercero(cls, invoice, sin_operacion):
        "Return the values that identify the supplier"
        party = invoice.party
        operacion = invoice.mx_diot_operacion or party.mx_diot_operacion
        if party.mx_receptor == 'publico' or operacion == '87':
            return {
                'tipo_tercero': diot_txt.GLOBAL,
                'operacion': '87',
                'rfc': diot_txt.RFC_GLOBAL,
                }
        if party.mx_receptor == 'extranjero':
            datos = cls._extranjero(invoice)
        else:
            rfc = party.mx_rfc
            if not rfc:
                raise DiotError(gettext('account_mx.msg_diot_no_rfc'))
            datos = {'tipo_tercero': diot_txt.NACIONAL, 'rfc': rfc}
            if not operacion:
                operacion = '85'
                sin_operacion[party] = None
        if operacion not in diot_txt.OPERACIONES[datos['tipo_tercero']]:
            raise DiotError(gettext('account_mx.msg_diot_operation'))
        return {'operacion': operacion, **datos}

    @classmethod
    def _extranjero(cls, invoice):
        party = invoice.party
        identifiers = [
            i.code for i in party.identifiers
            if i.type not in {'mx_vat', 'mx_rfc'}]
        if party.tax_identifier and party.tax_identifier.code in identifiers:
            identifiers.insert(0, party.tax_identifier.code)
        if not identifiers:
            raise DiotError(gettext('account_mx.msg_diot_no_identifier'))
        address = invoice.invoice_address
        country = address.country if address else None
        if not country or country.code == 'MX':
            raise DiotError(gettext('account_mx.msg_diot_no_country'))
        datos = {
            'tipo_tercero': diot_txt.EXTRANJERO,
            'id_fiscal': identifiers[0],
            'nombre': party.name or '',
            'pais': country.code3,
            }
        if country.code3 not in diot_txt.PAISES:
            datos['pais'] = diot_txt.OTRO_PAIS
            datos['lugar'] = country.name
        return datos
