# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
import logging
import os
import tempfile

from trytond.model import ModelSQL, ModelView, Unique, fields
from trytond.modules.account_invoice_mx_cfdi.sat import SATMixin
from trytond.modules.account_invoice_mx_cfdi.sat_catalog import download
from trytond.pool import Pool, PoolMeta

from . import sat_catalog
from .catalogs import UNIDAD_ADUANA

logger = logging.getLogger(__name__)


class SATFraccion(SATMixin, ModelSQL, ModelView):
    __name__ = 'mx.sat.fraccion'
    __string__ = "Tariff Code"
    unidad = fields.Selection(
        [(None, '')] + UNIDAD_ADUANA, "Customs Unit", readonly=True,
        sort=False)
    unidad_string = unidad.translated('unidad')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        t = cls.__table__()
        cls._sql_constraints = [
            ('code_unique', Unique(t, t.code),
                'account_invoice_mx_cfdi.msg_sat_code_unique'),
            ]


class SATConfiguration(metaclass=PoolMeta):
    __name__ = 'mx.sat.configuration'
    fraccion_source = fields.Char("Tariff Codes Loaded", readonly=True)


class SATCatalog(metaclass=PoolMeta):
    __name__ = 'mx.sat.catalog'

    @classmethod
    def load_fracciones(cls, data):
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        Fraccion = pool.get('mx.sat.fraccion')
        stats = {
            Fraccion.__name__: Fraccion.import_rows(data['fracciones'])}
        config = Configuration(1)
        config.fraccion_source = data['source']
        config.save()
        return stats

    @classmethod
    def load_snapshot(cls):
        stats = super().load_snapshot()
        stats.update(cls.load_fracciones(sat_catalog.read_snapshot()))
        return stats

    @classmethod
    def load_latest(cls, force=False):
        pool = Pool()
        Configuration = pool.get('mx.sat.configuration')
        stats = super().load_latest(force=force)
        url = sat_catalog.latest_url()
        source = url.rsplit('/', 1)[-1]
        if not force and Configuration(1).fraccion_source == source:
            logger.info("Tariff codes up to date: %s", source)
            return stats
        with tempfile.TemporaryDirectory() as tmp:
            path = download(url, os.path.join(tmp, source))
            data = sat_catalog.parse_xls(path, source)
        return {**(stats or {}), **cls.load_fracciones(data)}
