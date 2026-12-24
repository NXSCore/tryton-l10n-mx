# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Encryption of the secrets of the company (CSD key and passwords).

The encryption key lives in trytond.conf, outside of the database:

    [account_invoice_mx_cfdi]
    fernet_key = ...

Several can be set separated by commas: the first one encrypts and the others
only decrypt, in order to rotate them.
"""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from trytond import config
from trytond.i18n import gettext

from .exceptions import CFDIError


def _fernet():
    keys = config.get(
        'account_invoice_mx_cfdi', 'fernet_key', default='') or ''
    keys = [k.strip() for k in keys.split(',') if k.strip()]
    try:
        if not keys:
            raise ValueError("fernet_key")
        return MultiFernet([Fernet(k) for k in keys])
    except ValueError as error:
        raise CFDIError(gettext(
                'account_invoice_mx_cfdi.msg_fernet_key')) from error


def encrypt(value):
    if not value:
        return None
    if isinstance(value, str):
        value = value.encode('utf-8')
    return _fernet().encrypt(bytes(value))


def decrypt(value):
    if not value:
        return None
    try:
        return _fernet().decrypt(bytes(value))
    except InvalidToken as error:
        raise CFDIError(gettext(
                'account_invoice_mx_cfdi.msg_fernet_token')) from error
