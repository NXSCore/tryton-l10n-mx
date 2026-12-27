##############################
Mexican Account Reports Module
##############################

The *Mexican Account Reports Module* provides the four basic financial
statements
used in Mexico, a trial balance and an aged balance by document.
The statements are defined by lines that can be modified or copied, and are
displayed on screen, printed or exported to a spreadsheet.

Installation
============

Requires Tryton 8.2.
From a copy of the `repository
<https://github.com/NXSCore/tryton-l10n-mx>`_:

.. code-block:: bash

   pip install ./account_invoice_mx_cfdi ./account_mx_electronic ./account_mx_reports
   trytond-admin -c trytond.conf -d DATABASE -u account_mx_reports --activate-dependencies

Make a backup of the database first.

Documentation
=============

There is nothing to set up: the statements are ready once the accounts have
their SAT grouping code.

* `Usage <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx_reports/doc/usage.rst>`__
* `Design <https://github.com/NXSCore/tryton-l10n-mx/blob/8.2/account_mx_reports/doc/design.rst>`__

Tests
=====

.. code-block:: bash

   DB_NAME=:memory: python -m unittest discover -s trytond.modules.account_mx_reports

License
=======

GPL-3.0-or-later.
See the ``COPYRIGHT`` and ``LICENSE`` files.
