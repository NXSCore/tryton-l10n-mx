*************
Configuration
*************

The *Account Invoice Mexican CFDI Module* uses values from the
``[account_invoice_mx_cfdi]`` section of the configuration file.

.. _config-account_invoice_mx_cfdi.fernet_key:

``fernet_key``
==============

The `Fernet <https://cryptography.io/en/latest/fernet/>`_ keys used to encrypt
the secrets of the company, separated by commas.
The first one encrypts and the others only decrypt, in order to rotate them.

There is no default value.
