####################################
Mexican Electronic Accounting Module
####################################

The *Mexican Electronic Accounting Module* generates the files of the
electronic
accounting that companies submit to the SAT, as defined by the Anexo 24
version 1.3: the chart of accounts, the trial balance, the journal entries with
the bank data of the payments, the account ledger and the folio ledger.

Installation
============

Requires Tryton 8.2.
From a copy of the `repository
<https://github.com/NXSCore/tryton-l10n-mx>`_:

.. code-block:: bash

   pip install ./account_invoice_mx_cfdi ./account_mx_electronic
   trytond-admin -c trytond.conf -d DATABASE -u account_mx_electronic --activate-dependencies

Make a backup of the database first.

Documentation
=============

To start, set up the SAT grouping code of the accounts.

* `Setup <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx_electronic/doc/setup.rst>`__
* `Usage <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx_electronic/doc/usage.rst>`__
* `Design <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx_electronic/doc/design.rst>`__

Tests
=====

.. code-block:: bash

   DB_NAME=:memory: python -m unittest discover -s trytond.modules.account_mx_electronic

License
=======

GPL-3.0-or-later.
See the ``COPYRIGHT`` and ``LICENSE`` files.
