# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.i18n import gettext
from trytond.modules.account_invoice_mx_cfdi.report import numero
from trytond.pool import Pool, PoolMeta

from .cce import NAMESPACE


class InvoiceCFDI(metaclass=PoolMeta):
    __name__ = 'account.invoice.mx_cfdi'

    @classmethod
    def get_context(cls, records, header, data):
        context = super().get_context(records, header, data)
        node = context['cfdi'].find('.//{%s}ComercioExterior' % NAMESPACE)
        if node is not None:
            context['complementos'].append(cls._mx_comercio_exterior(node))
        return context

    @classmethod
    def _mx_comercio_exterior(cls, node):
        pool = Pool()
        Fraccion = pool.get('mx.sat.fraccion')
        units = dict(Fraccion.fields_get(['unidad'])['unidad']['selection'])

        def label(name):
            return gettext('account_invoice_mx_export.msg_report_' + name)

        def address(name):
            domicilio = node.find('{*}%s/{*}Domicilio' % name)
            if domicilio is None:
                return
            return ', '.join(filter(None, map(domicilio.get, [
                            'Calle', 'NumeroExterior', 'NumeroInterior',
                            'Municipio', 'Estado', 'Pais', 'CodigoPostal'])))

        values = [
            ('pedimento', node.get('ClaveDePedimento')),
            ('incoterm', node.get('Incoterm')),
            ('rate', numero(node.get('TipoCambioUSD'), 4)),
            ('total', numero(node.get('TotalUSD'))),
            ('origin', node.get('NumCertificadoOrigen')),
            ('trusted', node.get('NumeroExportadorConfiable')),
            ('sender', address('Emisor')),
            ('recipient', address('Receptor')),
            ]
        consignee = node.find('{*}Destinatario')
        if consignee is not None:
            values.append(('consignee', ', '.join(filter(None, [
                                consignee.get('Nombre'),
                                consignee.get('NumRegIdTrib'),
                                address('Destinatario')]))))
        values.append(('remarks', node.get('Observaciones')))
        headers = [label(n) for n in [
                'product', 'tariff', 'quantity', 'unit', 'unit_value',
                'value']]
        rows = [[
                m.get('NoIdentificacion'),
                m.get('FraccionArancelaria') or '',
                numero(m.get('CantidadAduana'), 0),
                units.get(m.get('UnidadAduana'), m.get('UnidadAduana')),
                numero(m.get('ValorUnitarioAduana')),
                numero(m.get('ValorDolares')),
                ] for m in node.iterfind('{*}Mercancias/{*}Mercancia')]
        return (
            label('title'), [(label(n), v) for n, v in values if v],
            headers, rows)
