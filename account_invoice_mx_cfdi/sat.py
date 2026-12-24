# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"SAT catalogs (Anexo 20, CFDI 4.0) as Tryton models"
import datetime as dt
import logging
import os
import tempfile

from sql import Column

from trytond.i18n import gettext
from trytond.model import (
    DeactivableMixin, Index, ModelSingleton, ModelSQL, ModelView, Unique,
    fields)
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval
from trytond.tools import grouped_slice, reduce_ids
from trytond.transaction import Transaction
from trytond.wizard import Button, StateTransition, StateView, Wizard

from . import sat_catalog

logger = logging.getLogger(__name__)

CATALOGS = [
    ('c_RegimenFiscal', "Tax Regime"),
    ('c_UsoCFDI', "CFDI Use"),
    ('c_FormaPago', "Payment Form"),
    ('c_MetodoPago', "Payment Method"),
    ('c_Impuesto', "Tax"),
    ('c_ObjetoImp', "Tax Object"),
    ('c_TipoRelacion', "Relation Type"),
    ('c_Exportacion', "Export"),
    ('c_TipoDeComprobante', "Voucher Type"),
    ('c_Moneda', "Currency"),
    ('c_Pais', "Country"),
    ('c_Estado', "State"),
    ('c_Periodicidad', "Periodicity"),
    ('c_Meses', "Months"),
    ]


def _date(value):
    return dt.date.fromisoformat(value) if value else None


class SATMixin(DeactivableMixin):
    __slots__ = ()
    code = fields.Char("Code", required=True, readonly=True)
    name = fields.Char("Description", readonly=True)
    valid_from = fields.Date("Start of Validity", readonly=True)
    valid_to = fields.Date("End of Validity", readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order.insert(0, ('code', 'ASC'))
        t = cls.__table__()
        cls._sql_indexes.add(Index(t, (t.code, Index.Similarity())))

    def get_rec_name(self, name):
        if self.name:
            return '%s - %s' % (self.code, self.name)
        return self.code

    _rec_name_text_fields = ['name']

    @classmethod
    def search_rec_name(cls, name, clause):
        _, operator, operand, *extra = clause
        if operator.startswith('!') or operator.startswith('not '):
            bool_op = 'AND'
        else:
            bool_op = 'OR'
        if (operator in {'ilike', 'like'} and isinstance(operand, str)
                and len(operand.strip('% ').split()) > 1):
            # Several words: all must be in some text field ("computador
            # portatil" -> "Computadores portátiles")
            return ['AND'] + [
                ['OR'] + [(f, operator, '%' + word + '%', *extra)
                    for f in cls._rec_name_text_fields]
                for word in operand.strip('% ').split()]
        code_value = operand
        if operator.endswith('like') and isinstance(operand, str):
            code_value = operand.strip('%') + '%'
        return [bool_op, ('code', operator, code_value, *extra)] + [
            (f, operator, operand, *extra)
            for f in cls._rec_name_text_fields]

    def is_valid(self, date=None):
        date = date or dt.date.today()
        return (self.active
            and (not self.valid_from or self.valid_from <= date)
            and (not self.valid_to or self.valid_to >= date))

    # Import ----------------------------------------------------------
    @classmethod
    def _import_key(cls, row):
        return row['code']

    @classmethod
    def _import_values(cls, row):
        values = {k: v for k, v in row.items() if k in cls._fields}
        for name in ['valid_from', 'valid_to']:
            if name in values:
                values[name] = _date(values[name])
        values['active'] = True
        return values

    @classmethod
    def _import_normalize(cls, name, value):
        field = cls._fields[name]
        if isinstance(field, fields.Boolean):
            return bool(value)
        if value == '':
            return None
        if isinstance(field, fields.Date) and isinstance(value, str):
            return dt.date.fromisoformat(value)
        return value

    @classmethod
    def import_rows(cls, rows, deactivate_missing=True):
        """Create and update records; deactivate those that no longer exist.

        It uses SQL in batches: the catalog has more than 150 000 codes and the
        ORM would take minutes to validate each record.
        """
        transaction = Transaction()
        cursor = transaction.connection.cursor()
        table = cls.__table__()
        user = transaction.user
        now = dt.datetime.now()

        values_list = []
        for row in rows:
            values = cls._import_values(row)
            values_list.append({k: cls._import_normalize(k, v)
                    for k, v in values.items()})
        fnames = sorted({k for v in values_list for k in v})
        columns = [Column(table, f) for f in fnames]

        existing = {}
        cursor.execute(*table.select(table.id, *columns))
        for row in cursor:
            rec = {f: cls._import_normalize(f, v)
                for f, v in zip(fnames, row[1:])}
            rec['id'] = row[0]
            existing[cls._import_key(rec)] = rec

        to_create, to_write, seen = [], [], set()
        for values in values_list:
            key = cls._import_key(values)
            if key in seen:
                continue
            seen.add(key)
            current = existing.get(key)
            if current is None:
                to_create.append(values)
                continue
            changes = {k: v for k, v in values.items() if current.get(k) != v}
            if changes:
                to_write.append((current['id'], changes))

        insert_columns = [table.create_uid, table.create_date] + columns
        for i in range(0, len(to_create), 500):
            cursor.execute(*table.insert(insert_columns, [
                        [user, now] + [v.get(f) for f in fnames]
                        for v in to_create[i:i + 500]]))
        for id_, changes in to_write:
            names = sorted(changes)
            cursor.execute(*table.update(
                    [Column(table, n) for n in names]
                    + [table.write_uid, table.write_date],
                    [changes[n] for n in names] + [user, now],
                    where=table.id == id_))
        deactivated = []
        if deactivate_missing:
            deactivated = [r['id'] for k, r in existing.items()
                if k not in seen and r.get('active', True)]
            for sub_ids in grouped_slice(
                    deactivated, 1000):
                cursor.execute(*table.update(
                        [table.active, table.write_uid, table.write_date],
                        [False, user, now],
                        where=reduce_ids(table.id, sub_ids)))
        return len(to_create), len(to_write), len(deactivated)


class SATCode(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.code'
    __string__ = "SAT Catalog Code"
    catalog = fields.Selection(
        CATALOGS, "Catalog", required=True, readonly=True, sort=False)
    fisica = fields.Boolean("Natural Person", readonly=True)
    moral = fields.Boolean("Legal Entity", readonly=True)
    regimenes = fields.Char(
        "Tax Regimes of the Recipient", readonly=True,
        states={'invisible': Eval('catalog') != 'c_UsoCFDI'},
        help="The tax regimes of the recipient for which the use applies.")
    parent = fields.Char("Parent", readonly=True,
        states={'invisible': Eval('catalog') != 'c_Estado'})
    decimales = fields.Char("Decimals", readonly=True,
        states={'invisible': Eval('catalog') != 'c_Moneda'})

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('catalog_code_unique', Unique(t, t.catalog, t.code),
                'account_invoice_mx_cfdi.msg_sat_catalog_code_unique'),
            ]
        cls._order.insert(0, ('catalog', 'ASC'))

    @classmethod
    def _import_key(cls, row):
        return (row['catalog'], row['code'])

    @classmethod
    def get(cls, catalog, code):
        "Return the active record of `catalog` with `code` or None"
        records = cls.search([
                ('catalog', '=', catalog),
                ('code', '=', code),
                ], limit=1)
        return records[0] if records else None

    def allows_regimen(self, regimen_code):
        if not self.regimenes:
            return True
        return regimen_code in self.regimenes.split(',')


class SATProdServ(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.prodserv'
    __string__ = "SAT Product or Service Code"
    iva = fields.Char("Include Transferred VAT", readonly=True)
    ieps = fields.Char("Include Transferred IEPS", readonly=True)
    complemento = fields.Char("Complement to Include", readonly=True)
    franja_fronteriza = fields.Boolean(
        "Border Region Incentive", readonly=True)
    keywords = fields.Char("Similar Words", readonly=True)
    _rec_name_text_fields = ['name', 'keywords']

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code),
                'account_invoice_mx_cfdi.msg_sat_code_unique'),
            ]



class SATUnidad(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.unidad'
    __string__ = "SAT Unit Code"
    description = fields.Text("Detail", readonly=True)
    symbol = fields.Char("Symbol", readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code),
                'account_invoice_mx_cfdi.msg_sat_code_unique'),
            ]


class SATCodigoPostal(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.codigo_postal'
    __string__ = "SAT Postal Code"
    estado = fields.Char("State", readonly=True)
    municipio = fields.Char("Municipality", readonly=True)
    localidad = fields.Char("Locality", readonly=True)
    franja_fronteriza = fields.Boolean(
        "Border Region Incentive", readonly=True)
    huso_horario = fields.Char("Time Zone", readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code),
                'account_invoice_mx_cfdi.msg_sat_code_unique'),
            ]

    def get_rec_name(self, name):
        return '%s (%s)' % (self.code, self.estado) if self.estado \
            else self.code

    @classmethod
    def search_rec_name(cls, name, clause):
        _, operator, operand, *extra = clause
        if operator.endswith('like') and isinstance(operand, str):
            operand = operand.strip('%') + '%'
        return [('code', operator, operand, *extra)]


class SATConfiguration(ModelSingleton, ModelSQL, ModelView):
    __name__ = 'mx.sat.configuration'
    __string__ = "SAT Catalogs Configuration"
    catalog_source = fields.Char("Catalog Loaded", readonly=True)
    catalog_date = fields.Date("Catalog Date", readonly=True)
    catalog_updated = fields.DateTime("Last Update", readonly=True)
    auto_update = fields.Boolean(
        "Update Automatically",
        help="The scheduled task downloads the SAT catalog when a new version "
        "is published.")

    @classmethod
    def default_auto_update(cls):
        return True


MODELS = [
    ('codes', 'mx.sat.code', "General Catalogs"),
    ('prodserv', 'mx.sat.prodserv', "c_ClaveProdServ"),
    ('unidad', 'mx.sat.unidad', "c_ClaveUnidad"),
    ('codigo_postal', 'mx.sat.codigo_postal', "c_CodigoPostal"),
    ]


class SATCatalog(ModelView):
    __name__ = 'mx.sat.catalog'
    __string__ = "SAT Catalogs Update"

    @classmethod
    def load(cls, data):
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        stats = {}
        for key, model, _ in MODELS:
            if key in data:
                stats[model] = pool.get(model).import_rows(data[key])
                logger.info("%s: %s creados, %s actualizados, %s "
                    "desactivados", model, *stats[model])
        config = Configuration(1)
        config.catalog_source = data.get('source')
        config.catalog_date = _date(data.get('date'))
        config.catalog_updated = dt.datetime.now()
        config.save()
        return stats

    @classmethod
    def load_snapshot(cls):
        "Load the copy of the catalog included in the module"
        return cls.load(sat_catalog.read_snapshot())

    @classmethod
    def load_xls(cls, path, source=None):
        return cls.load(sat_catalog.parse_xls(path, source))

    @classmethod
    def load_latest(cls, force=False):
        "Download the latest catalog from the SAT if it is newer"
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        url = sat_catalog.latest_url()
        source = url.rsplit('/', 1)[-1]
        config = Configuration(1)
        if not force and config.catalog_source == source:
            logger.info("SAT catalog up to date: %s", source)
            return None
        with tempfile.TemporaryDirectory() as tmp:
            path = sat_catalog.download(url, os.path.join(tmp, source))
            return cls.load_xls(path, source)

    @classmethod
    def update(cls):
        "Scheduled task"
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        if Configuration(1).auto_update:
            cls.load_latest()


class Cron(metaclass=PoolMeta):
    __name__ = 'ir.cron'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.method.selection.append(
            ('mx.sat.catalog|update', "Update SAT Catalogs"))
        cls.method.selection.append(
            ('account.invoice|mx_cron', "Stamping and Cancellation of CFDI"))


class UpdateCatalogStart(ModelView):
    __name__ = 'mx.sat.catalog.update.start'
    __string__ = "Update SAT Catalogs"
    source = fields.Selection([
            ('sat', "Download the latest version of the SAT"),
            ('file', "File catCFDI_V_4 (.xls)"),
            ('snapshot', "Copy included in the module"),
            ], "Source", required=True)
    file = fields.Binary("File", filename='filename',
        states={
            'invisible': Eval('source') != 'file',
            'required': Eval('source') == 'file',
            })
    filename = fields.Char("File Name")
    current = fields.Char("Current Catalog", readonly=True)
    snapshot = fields.Char("Copy of the Module", readonly=True)

    @classmethod
    def default_source(cls):
        return 'sat'


class UpdateCatalogResult(ModelView):
    __name__ = 'mx.sat.catalog.update.result'
    __string__ = "Update SAT Catalogs"
    summary = fields.Text("Result", readonly=True)


class UpdateCatalog(Wizard):
    "Update SAT Catalogs"
    __name__ = 'mx.sat.catalog.update'
    start = StateView('mx.sat.catalog.update.start',
        'account_invoice_mx_cfdi.sat_catalog_update_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Update", 'update', 'tryton-ok', default=True),
            ])
    update = StateTransition()
    result = StateView('mx.sat.catalog.update.result',
        'account_invoice_mx_cfdi.sat_catalog_update_result_view_form', [
            Button("Close", 'end', 'tryton-close', default=True),
            ])

    def default_start(self, fields):
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        config = Configuration(1)
        snapshot = sat_catalog.read_snapshot()
        return {
            'current': config.catalog_source or "(sin cargar)",
            'snapshot': snapshot.get('source'),
            }

    def transition_update(self):
        pool = Pool()
        Catalog = pool.get('mx.sat.catalog')
        Configuration = pool.get('mx.sat.configuration')
        if self.start.source == 'sat':
            stats = Catalog.load_latest(force=True)
        elif self.start.source == 'file':
            with tempfile.TemporaryDirectory() as tmp:
                name = os.path.basename(self.start.filename or 'catalogo.xls')
                path = os.path.join(tmp, name)
                with open(path, 'wb') as f:
                    f.write(self.start.file)
                stats = Catalog.load_xls(path, name)
        else:
            stats = Catalog.load_snapshot()
        lines = [
            gettext('account_invoice_mx_cfdi.msg_sat_catalog_source',
                source=Configuration(1).catalog_source), ""]
        labels = {
            m: pool.get(m).__names__()['model'] for _, m, _ in MODELS}
        for model, (created, written, deactivated) in (stats or {}).items():
            lines.append(gettext(
                    'account_invoice_mx_cfdi.msg_sat_catalog_result',
                    catalog=labels[model], created=created, written=written,
                    deactivated=deactivated))
        self.result.summary = '\n'.join(lines)
        return 'result'

    def default_result(self, fields):
        return {'summary': self.result.summary}
