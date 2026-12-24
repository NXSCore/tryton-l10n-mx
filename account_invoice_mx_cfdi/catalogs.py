# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Selecciones fijas que no forman parte de catCFDI.

Los catálogos del Anexo 20 (régimen, uso CFDI, formas de pago, claves de
producto, unidades, códigos postales...) son modelos: ver sat.py.
"""

TIPO_FACTOR = [
    ('Tasa', "Tasa"),
    ('Cuota', "Cuota"),
    ('Exento', "Exento"),
    ]

MOTIVO_CANCELACION = [
    (None, ''),
    ('01', "01 - Comprobante emitido con errores con relación"),
    ('02', "02 - Comprobante emitido con errores sin relación"),
    ('03', "03 - No se llevó a cabo la operación"),
    ('04', "04 - Operación nominativa relacionada en factura global"),
    ]

CFDI_STATE = [
    (None, ''),
    ('to_stamp', "Por timbrar"),
    ('error', "Rechazado por el PAC"),
    ('stamped', "Timbrado"),
    ('cancel_pending', "Cancelación pendiente"),
    ('cancelled', "Cancelado"),
    ]

PAC = [
    ('demo', "Demo (sin validez fiscal)"),
    ('finkok', "Finkok"),
    ]
