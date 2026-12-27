#############################
Mexican Export Invoice Module
#############################

The *Mexican Export Invoice Module* adds the foreign trade complement 2.0
(*Comercio Exterior*) to the electronic invoices of Mexico (CFDI 4.0).
It is required to sell goods with a definitive export, with the *pedimento*
code A1.

Installation
============

Requires Tryton 8.2.
From a copy of the `repository
<https://github.com/NXSCore/tryton-l10n-mx>`_:

.. code-block:: bash

   pip install ./account_invoice_mx_cfdi ./account_invoice_mx_export
   trytond-admin -c trytond.conf -d DATABASE -u account_invoice_mx_export --activate-dependencies

Make a backup of the database first.

Documentation
=============

* `Setup <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_export/doc/setup.rst>`__
* `Usage <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_export/doc/usage.rst>`__
* `Design <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_export/doc/design.rst>`__

Tests
=====

.. code-block:: bash

   DB_NAME=:memory: python -m unittest discover -s trytond.modules.account_invoice_mx_export

License
=======

GPL-3.0-or-later.
See the ``COPYRIGHT`` and ``LICENSE`` files.
