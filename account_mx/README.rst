######################
Mexican Account Module
######################

The *Mexican Account Module* defines a chart of accounts for Mexico based on
the
grouping codes of the SAT, with its taxes, tax codes and tax rules.
It also transfers the taxes to their final accounts when the invoices are paid,
because in Mexico the VAT is declared on a cash basis, and generates the file
of the DIOT.

Installation
============

Requires Tryton 8.2.
From a copy of the `repository
<https://github.com/NXSCore/tryton-l10n-mx>`_:

.. code-block:: bash

   pip install ./account_invoice_mx_cfdi ./account_mx_electronic ./account_mx
   trytond-admin -c trytond.conf -d DATABASE -u account_mx --activate-dependencies

Make a backup of the database first.

Documentation
=============

To start, set up the SAT catalogs and the chart of accounts.

* `Setup <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx/doc/setup.rst>`__
* `Usage <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx/doc/usage.rst>`__
* `Design <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx/doc/design.rst>`__
* `Development reference <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx/doc/reference.rst>`__

Tests
=====

.. code-block:: bash

   DB_NAME=:memory: python -m unittest discover -s trytond.modules.account_mx

License
=======

GPL-3.0-or-later.
See the ``COPYRIGHT`` and ``LICENSE`` files.
