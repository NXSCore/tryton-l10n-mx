# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Fixed selections that are not part of catCFDI.

The catalogs of the Anexo 20 (tax regimes, CFDI uses, payment forms, product
codes, units, postal codes...) are models: see sat.py.
"""

TIPO_FACTOR = [
    ('Tasa', "Rate"),
    ('Cuota', "Quota"),
    ('Exento', "Exempt"),
    ]

MOTIVO_CANCELACION = [
    (None, ''),
    ('01', "01 - Voucher issued with errors, with relation"),
    ('02', "02 - Voucher issued with errors, without relation"),
    ('03', "03 - The operation did not take place"),
    ('04', "04 - Nominative operation related to a global invoice"),
    ]

CFDI_STATE = [
    (None, ''),
    ('to_global', "In Global Invoice"),
    ('to_stamp', "To Stamp"),
    ('error', "Rejected by the PAC"),
    ('stamped', "Stamped"),
    ('cancel_pending', "Cancellation Pending"),
    ('cancelled', "Cancelled"),
    ]

PAC = [
    ('demo', "Demo (without fiscal validity)"),
    ('finkok', "Finkok"),
    ]
