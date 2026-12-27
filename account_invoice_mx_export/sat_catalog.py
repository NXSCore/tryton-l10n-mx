# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Reader of the tariff codes published by the SAT.

It does not use the database.

    python -m trytond.modules.account_invoice_mx_export.sat_catalog \\
        [c_FraccionArancelaria_YYYYMMDD.xls]
"""
import os
import re
import urllib.request

from trytond.modules.account_invoice_mx_cfdi import sat_catalog
from trytond.modules.account_invoice_mx_cfdi.sat_catalog import (
    DOCUMENTS_URL, USER_AGENT, _code, _date, _rows, _text, name_date)

PAGE_URL = (
    'http://omawww.sat.gob.mx/tramitesyservicios/Paginas/'
    'catalogos_emision_cfdi_complemento_ce.htm')
SNAPSHOT = os.path.join(
    os.path.dirname(__file__), 'data', 'fracciones.json.gz')
_NAME = re.compile(r'c_FraccionArancelaria_(\d{8})\.xls')


def latest_url(timeout=60):
    "URL of the latest tariff codes"
    req = urllib.request.Request(
        PAGE_URL, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        html = response.read().decode('utf-8', 'replace')
    dates = [d for d in set(_NAME.findall(html)) if name_date(d)]
    if not dates:
        raise ValueError("The tariff codes were not found")
    return '%sc_FraccionArancelaria_%s.xls' % (
        DOCUMENTS_URL, max(dates, key=name_date))


def parse_xls(path, source=None):
    import xlrd
    book = xlrd.open_workbook(path)
    sheet = book.sheet_by_name('c_FraccionArancelaria')
    return {
        'source': source or os.path.basename(path),
        'fracciones': [{
                'code': _code(row[0], 10),
                'name': _text(row[1]),
                'valid_from': _date(row[2], book.datemode),
                'valid_to': _date(row[3], book.datemode),
                'unidad': _code(row[4], 2) or None,
                } for row in _rows(sheet, 'c_FraccionArancelaria')],
        }


def read_snapshot():
    return sat_catalog.read_snapshot(SNAPSHOT)


if __name__ == '__main__':
    import sys
    import tempfile
    if len(sys.argv) > 1:
        path, name = sys.argv[1], os.path.basename(sys.argv[1])
    else:
        url = latest_url()
        name = url.rsplit('/', 1)[-1]
        path = sat_catalog.download(
            url, os.path.join(tempfile.mkdtemp(), name))
    data = parse_xls(path, name)
    sat_catalog.write_snapshot(data, SNAPSHOT)
    print(name, len(data['fracciones']))
