###################################
Account Invoice Mexican CFDI Module
###################################

The *Account Invoice Mexican CFDI Module* issues the electronic invoices
required
in Mexico by the SAT: the CFDI 4.0.
It generates, seals, stamps, cancels and prints the CFDI of the customer
invoices and credit notes, and the payment complement 2.0 (REP) of the invoices
paid in installments or later.

Installation
============

Requires Tryton 8.2.
From a copy of the `repository
<https://github.com/NXSCore/tryton-l10n-mx>`_:

.. code-block:: bash

   pip install ./account_invoice_mx_cfdi
   trytond-admin -c trytond.conf -d DATABASE -u account_invoice_mx_cfdi --activate-dependencies

Make a backup of the database first.

Documentation
=============

To start, set up the encryption key, the SAT catalogs and the company.

* `Setup <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_cfdi/doc/setup.rst>`__
* `Usage <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_cfdi/doc/usage.rst>`__
* `Configuration <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_cfdi/doc/configuration.rst>`__
* `Design <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_cfdi/doc/design.rst>`__
* `Development reference <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_invoice_mx_cfdi/doc/reference.rst>`__

Tests
=====

.. code-block:: bash

   DB_NAME=:memory: python -m unittest discover -s trytond.modules.account_invoice_mx_cfdi

License
=======

GPL-3.0-or-later.
See the ``COPYRIGHT`` and ``LICENSE`` files.
