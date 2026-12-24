# This file is part of account_mx_reports.  The COPYRIGHT file at the top
# level of this repository contains the full copyright notices and license
# terms.
from trytond.exceptions import UserError
from trytond.model.exceptions import ValidationError


class StatementCodesError(ValidationError):
    pass


class StatementFormulaError(ValidationError):
    pass


class StatementError(UserError):
    pass
