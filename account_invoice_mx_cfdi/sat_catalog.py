# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Lectura del catálogo oficial del SAT para CFDI 4.0 (catCFDI_V_4_*.xls).

No depende de Tryton.  `parse_xls` devuelve un diccionario serializable en
JSON que también se usa como copia local (`data/sat_catalogs.json.gz`).

    python -m trytond.modules.account_invoice_mx_cfdi.sat_catalog \
        [catCFDI_V_4_AAAAMMDD.xls]   # sin argumento descarga la última
"""
import datetime as dt
import gzip
import json
import os
import re
import urllib.request

ANEXO20_URL = (
    'http://omawww.sat.gob.mx/tramitesyservicios/Paginas/anexo_20.htm')
DOCUMENTS_URL = (
    'http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/')
SNAPSHOT = os.path.join(
    os.path.dirname(__file__), 'data', 'sat_catalogs.json.gz')
USER_AGENT = 'Mozilla/5.0 (compatible; Tryton CFDI catalog updater)'

# Catálogos pequeños que se guardan en el modelo genérico mx.sat.code
# nombre de hoja -> (ancho del código, columnas extra)
CODE_SHEETS = {
    'c_RegimenFiscal': 3,
    'c_UsoCFDI': None,
    'c_FormaPago': 2,
    'c_MetodoPago': None,
    'c_Impuesto': 3,
    'c_ObjetoImp': 2,
    'c_TipoRelacion': 2,
    'c_Exportacion': 2,
    'c_TipoDeComprobante': None,
    'c_Moneda': None,
    'c_Pais': None,
    'c_Estado': None,
    'c_Periodicidad': 2,
    'c_Meses': 2,
    }


def name_date(value):
    """Fecha del nombre del archivo.

    El SAT la ha publicado como AAAAMMDD y como DDMMAAAA.
    """
    for fmt in ('%Y%m%d', '%d%m%Y'):
        try:
            date = dt.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
        if 2017 <= date.year < 2100:
            return date
    return None


def latest_url(timeout=60):
    "URL del catálogo CFDI 4.0 más reciente publicado en el Anexo 20"
    req = urllib.request.Request(ANEXO20_URL, headers={
            'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        html = response.read().decode('utf-8', 'replace')
    names = set(re.findall(r'catCFDI_V_4_(\d{8})\.xls', html))
    if not names:
        raise ValueError("No se encontró el catálogo en el Anexo 20")
    name = max(names, key=lambda n: name_date(n) or dt.date.min)
    return DOCUMENTS_URL + 'catCFDI_V_4_%s.xls' % name


def download(url, path, timeout=300):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response, \
            open(path, 'wb') as f:
        while chunk := response.read(1 << 20):
            f.write(chunk)
    return path


# ---------------------------------------------------------------------------
def _text(value):
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value)
    return ' '.join(str(value).split())


def _code(value, width=None):
    code = _text(value)
    if width and code.isdigit():
        code = code.zfill(width)
    return code


def _date(value, datemode):
    if isinstance(value, float) and value > 0:
        import xlrd
        return xlrd.xldate_as_datetime(value, datemode).date().isoformat()
    if isinstance(value, str) and value.strip():
        for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
            try:
                return dt.datetime.strptime(
                    value.strip(), fmt).date().isoformat()
            except ValueError:
                pass
    return None


def _yes(value):
    return _text(value).lower() in {'sí', 'si', '1'}


def _rows(sheet, header):
    "Filas de datos después de la fila cuyo primer valor es `header`"
    start = None
    for i in range(min(sheet.nrows, 15)):
        if _text(sheet.cell_value(i, 0)) == header:
            start = i + 1
            break
    if start is None:
        raise ValueError("Encabezado %s no encontrado en %s" % (
                header, sheet.name))
    for i in range(start, sheet.nrows):
        row = sheet.row_values(i)
        code = _text(row[0])
        if not code or code.lower().startswith('continúa'):
            continue
        yield row


def _header_index(sheet, header, names):
    "Índices de columnas por nombre (tolerante a espacios)"
    for i in range(min(sheet.nrows, 15)):
        if _text(sheet.cell_value(i, 0)) == header:
            cells = [_text(c).lower() for c in sheet.row_values(i)]
            return {n: next((j for j, c in enumerate(cells)
                            if c.startswith(n.lower())), None)
                for n in names}
    return {}


def _version(sheet, datemode):
    "Fila de 'Versión catálogo' / 'Fecha publicación'"
    for i in range(min(sheet.nrows, 10)):
        if _text(sheet.cell_value(i, 0)) == 'Versión CFDI':
            row = sheet.row_values(i + 1)
            return {
                'version': _text(row[1]),
                'revision': _text(row[2]),
                'published': _date(row[3], datemode),
                }
    return {}


def parse_xls(path, source=None):
    import xlrd
    book = xlrd.open_workbook(path, on_demand=True)
    dm = book.datemode
    result = {
        'source': source or os.path.basename(path),
        'codes': [],
        'prodserv': [],
        'unidad': [],
        'codigo_postal': [],
        'versions': {},
        }
    m = re.search(r'catCFDI_V_4_(\d{8})', result['source'])
    date = name_date(m.group(1)) if m else None
    if date:
        result['date'] = date.isoformat()

    for name, width in CODE_SHEETS.items():
        sheet = book.sheet_by_name(name)
        result['versions'][name] = _version(sheet, dm)
        idx = _header_index(sheet, name, [
                'Descripción', 'Nombre del estado', 'c_Pais',
                'Física', 'Aplica para tipo persona', 'Moral',
                'Fecha inicio de vigencia', 'Fecha de inicio de vigencia',
                'Fecha fin de vigencia', 'Fecha de fin de vigencia',
                'Régimen Fiscal Receptor', 'Decimales'])
        desc = idx.get('Descripción')
        if desc is None:
            desc = idx.get('Nombre del estado')
        start = idx.get('Fecha inicio de vigencia')
        if start is None:
            start = idx.get('Fecha de inicio de vigencia')
        end = idx.get('Fecha fin de vigencia')
        if end is None:
            end = idx.get('Fecha de fin de vigencia')
        fisica = idx.get('Física')
        if fisica is None:
            fisica = idx.get('Aplica para tipo persona')
        moral = idx.get('Moral')
        if moral is None and fisica is not None and name == 'c_UsoCFDI':
            moral = fisica + 1
        seen = set()
        for row in _rows(sheet, name):
            code = _code(row[0], width)
            if code in seen:
                continue
            seen.add(code)
            record = {
                'catalog': name,
                'code': code,
                'name': _text(row[desc]).rstrip('.') if desc is not None
                else '',
                'valid_from': _date(row[start], dm)
                if start is not None else None,
                'valid_to': _date(row[end], dm) if end is not None else None,
                }
            if fisica is not None:
                record['fisica'] = _yes(row[fisica])
                record['moral'] = _yes(row[moral])
            if name == 'c_UsoCFDI':
                regimenes = _text(row[idx['Régimen Fiscal Receptor']])
                record['regimenes'] = ','.join(
                    r.strip() for r in regimenes.split(',') if r.strip())
            if name == 'c_Estado':
                record['parent'] = _text(row[idx['c_Pais']])
            if name == 'c_Moneda' and idx.get('Decimales') is not None:
                record['decimales'] = _text(row[idx['Decimales']])
            result['codes'].append(record)

    sheet = book.sheet_by_name('c_ClaveProdServ')
    result['versions']['c_ClaveProdServ'] = _version(sheet, dm)
    for row in _rows(sheet, 'c_ClaveProdServ'):
        result['prodserv'].append({
                'code': _code(row[0], 8),
                'name': _text(row[1]),
                'iva': _text(row[2]),
                'ieps': _text(row[3]),
                'complemento': _text(row[4]),
                'valid_from': _date(row[5], dm),
                'valid_to': _date(row[6], dm),
                'franja_fronteriza': _text(row[7]) == '1',
                'keywords': _text(row[8]),
                })

    sheet = book.sheet_by_name('c_ClaveUnidad')
    result['versions']['c_ClaveUnidad'] = _version(sheet, dm)
    for row in _rows(sheet, 'c_ClaveUnidad'):
        result['unidad'].append({
                'code': _code(row[0], 2),
                'name': _text(row[1]),
                'description': _text(row[2]),
                'valid_from': _date(row[4], dm),
                'valid_to': _date(row[5], dm),
                'symbol': _text(row[6]),
                })

    for name in book.sheet_names():
        if not name.startswith('c_CodigoPostal'):
            continue
        sheet = book.sheet_by_name(name)
        result['versions']['c_CodigoPostal'] = _version(sheet, dm)
        for row in _rows(sheet, 'c_CodigoPostal'):
            code = _code(row[0], 5)
            if not code.isdigit():
                continue
            result['codigo_postal'].append({
                    'code': code,
                    'estado': _text(row[1]),
                    'municipio': _text(row[2]),
                    'localidad': _text(row[3]),
                    'franja_fronteriza': _text(row[4]) == '1',
                    'valid_from': _date(row[5], dm),
                    'valid_to': _date(row[6], dm),
                    'huso_horario': _text(row[7]),
                    })
    book.release_resources()
    return result


def write_snapshot(data, path=SNAPSHOT):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))


def read_snapshot(path=SNAPSHOT):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


if __name__ == '__main__':
    import sys
    import tempfile
    if len(sys.argv) > 1:
        xls = sys.argv[1]
        source = os.path.basename(xls)
    else:
        url = latest_url()
        source = url.rsplit('/', 1)[-1]
        print("Descargando", url)
        xls = download(url, os.path.join(tempfile.mkdtemp(), source))
    data = parse_xls(xls, source)
    write_snapshot(data)
    print(source, {k: len(v) for k, v in data.items()
            if isinstance(v, list)})
