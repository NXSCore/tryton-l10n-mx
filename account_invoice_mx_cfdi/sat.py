# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Catálogos del SAT (Anexo 20, CFDI 4.0) como modelos de Tryton."""
import datetime as dt
import logging
import os
import tempfile

from sql import Column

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
    ('c_RegimenFiscal', "Régimen Fiscal"),
    ('c_UsoCFDI', "Uso CFDI"),
    ('c_FormaPago', "Forma de Pago"),
    ('c_MetodoPago', "Método de Pago"),
    ('c_Impuesto', "Impuesto"),
    ('c_ObjetoImp', "Objeto de Impuesto"),
    ('c_TipoRelacion', "Tipo de Relación"),
    ('c_Exportacion', "Exportación"),
    ('c_TipoDeComprobante', "Tipo de Comprobante"),
    ('c_Moneda', "Moneda"),
    ('c_Pais', "País"),
    ('c_Estado', "Estado"),
    ('c_Periodicidad', "Periodicidad"),
    ('c_Meses', "Meses"),
    ]


def _date(value):
    return dt.date.fromisoformat(value) if value else None


class SATMixin(DeactivableMixin):
    __slots__ = ()
    code = fields.Char("Clave", required=True, readonly=True)
    name = fields.Char("Descripción", readonly=True)
    valid_from = fields.Date("Inicio de vigencia", readonly=True)
    valid_to = fields.Date("Fin de vigencia", readonly=True)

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
            # Varias palabras: todas deben aparecer en algún campo de texto
            # ("computador portatil" -> "Computadores portátiles")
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

    # Importación ----------------------------------------------------------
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
        """Crea/actualiza registros; desactiva los que ya no existen.

        Usa SQL directo por lotes: el catálogo tiene más de 150 000 claves y
        el ORM tardaría minutos validando cada registro.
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
    __string__ = "Clave de catálogo SAT"
    catalog = fields.Selection(
        CATALOGS, "Catálogo", required=True, readonly=True, sort=False)
    fisica = fields.Boolean("Persona física", readonly=True)
    moral = fields.Boolean("Persona moral", readonly=True)
    regimenes = fields.Char(
        "Regímenes del receptor", readonly=True,
        states={'invisible': Eval('catalog') != 'c_UsoCFDI'},
        help="Régimenes fiscales del receptor para los que aplica el uso.")
    parent = fields.Char("Padre", readonly=True,
        states={'invisible': Eval('catalog') != 'c_Estado'})
    decimales = fields.Char("Decimales", readonly=True,
        states={'invisible': Eval('catalog') != 'c_Moneda'})

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('catalog_code_unique', Unique(t, t.catalog, t.code),
                "La clave debe ser única por catálogo."),
            ]
        cls._order.insert(0, ('catalog', 'ASC'))

    @classmethod
    def _import_key(cls, row):
        return (row['catalog'], row['code'])

    @classmethod
    def get(cls, catalog, code):
        "Devuelve el registro activo de `catalog` con `code` o None"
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
    __string__ = "Clave de producto o servicio SAT (c_ClaveProdServ)"
    iva = fields.Char("Incluir IVA trasladado", readonly=True)
    ieps = fields.Char("Incluir IEPS trasladado", readonly=True)
    complemento = fields.Char("Complemento que debe incluir", readonly=True)
    franja_fronteriza = fields.Boolean(
        "Estímulo franja fronteriza", readonly=True)
    keywords = fields.Char("Palabras similares", readonly=True)
    _rec_name_text_fields = ['name', 'keywords']

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code), "La clave debe ser única."),
            ]



class SATUnidad(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.unidad'
    __string__ = "Clave de unidad SAT (c_ClaveUnidad)"
    description = fields.Text("Detalle", readonly=True)
    symbol = fields.Char("Símbolo", readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code), "La clave debe ser única."),
            ]


class SATCodigoPostal(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.codigo_postal'
    __string__ = "Código postal SAT (c_CodigoPostal)"
    estado = fields.Char("Estado", readonly=True)
    municipio = fields.Char("Municipio", readonly=True)
    localidad = fields.Char("Localidad", readonly=True)
    franja_fronteriza = fields.Boolean(
        "Estímulo franja fronteriza", readonly=True)
    huso_horario = fields.Char("Huso horario", readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code), "La clave debe ser única."),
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
    __string__ = "Configuración de catálogos SAT"
    catalog_source = fields.Char("Catálogo cargado", readonly=True)
    catalog_date = fields.Date("Fecha del catálogo", readonly=True)
    catalog_updated = fields.DateTime("Última actualización", readonly=True)
    auto_update = fields.Boolean(
        "Actualizar automáticamente",
        help="La tarea programada descarga el catálogo del SAT cuando se "
        "publica una versión nueva.")

    @classmethod
    def default_auto_update(cls):
        return True


MODELS = [
    ('codes', 'mx.sat.code', "Catálogos generales"),
    ('prodserv', 'mx.sat.prodserv', "c_ClaveProdServ"),
    ('unidad', 'mx.sat.unidad', "c_ClaveUnidad"),
    ('codigo_postal', 'mx.sat.codigo_postal', "c_CodigoPostal"),
    ]


class SATCatalog(ModelView):
    __name__ = 'mx.sat.catalog'
    __string__ = "Actualización de catálogos SAT"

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
        "Carga la copia del catálogo incluida en el módulo"
        return cls.load(sat_catalog.read_snapshot())

    @classmethod
    def load_xls(cls, path, source=None):
        return cls.load(sat_catalog.parse_xls(path, source))

    @classmethod
    def load_latest(cls, force=False):
        "Descarga del SAT el catálogo más reciente si es más nuevo"
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        url = sat_catalog.latest_url()
        source = url.rsplit('/', 1)[-1]
        config = Configuration(1)
        if not force and config.catalog_source == source:
            logger.info("Catálogo SAT al día: %s", source)
            return None
        with tempfile.TemporaryDirectory() as tmp:
            path = sat_catalog.download(url, os.path.join(tmp, source))
            return cls.load_xls(path, source)

    @classmethod
    def update(cls):
        "Tarea programada"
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
            ('mx.sat.catalog|update', "Actualizar catálogos SAT"))
        cls.method.selection.append(
            ('account.invoice|mx_cron', "Timbrado y cancelación de CFDI"))


class UpdateCatalogStart(ModelView):
    __name__ = 'mx.sat.catalog.update.start'
    __string__ = "Actualizar catálogos SAT"
    source = fields.Selection([
            ('sat', "Descargar la última versión del SAT"),
            ('file', "Archivo catCFDI_V_4 (.xls)"),
            ('snapshot', "Copia incluida en el módulo"),
            ], "Origen", required=True)
    file = fields.Binary("Archivo", filename='filename',
        states={
            'invisible': Eval('source') != 'file',
            'required': Eval('source') == 'file',
            })
    filename = fields.Char("Nombre del archivo")
    current = fields.Char("Catálogo actual", readonly=True)
    snapshot = fields.Char("Copia del módulo", readonly=True)

    @classmethod
    def default_source(cls):
        return 'sat'


class UpdateCatalogResult(ModelView):
    __name__ = 'mx.sat.catalog.update.result'
    __string__ = "Actualizar catálogos SAT"
    summary = fields.Text("Resultado", readonly=True)


class UpdateCatalog(Wizard):
    "Actualizar catálogos SAT"
    __name__ = 'mx.sat.catalog.update'
    start = StateView('mx.sat.catalog.update.start',
        'account_invoice_mx_cfdi.sat_catalog_update_start_view_form', [
            Button("Cancelar", 'end', 'tryton-cancel'),
            Button("Actualizar", 'update', 'tryton-ok', default=True),
            ])
    update = StateTransition()
    result = StateView('mx.sat.catalog.update.result',
        'account_invoice_mx_cfdi.sat_catalog_update_result_view_form', [
            Button("Cerrar", 'end', 'tryton-close', default=True),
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
        lines = ["Catálogo: %s" % Configuration(1).catalog_source, ""]
        labels = {model: label for _, model, label in MODELS}
        for model, (created, written, deactivated) in (stats or {}).items():
            lines.append("%s: %s nuevas, %s actualizadas, %s dadas de baja"
                % (labels[model], created, written, deactivated))
        self.result.summary = '\n'.join(lines)
        return 'result'

    def default_result(self, fields):
        return {'summary': self.result.summary}
