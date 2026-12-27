# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
from trytond.modules.account_invoice_mx_cfdi.exceptions import CFDIError


class ExportError(CFDIError):
    pass
