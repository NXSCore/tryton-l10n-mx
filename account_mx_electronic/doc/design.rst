******
Design
******

The *Mexican Electronic Accounting Module* introduces or extends the following
concepts:

.. _model-mx.sat.codigo_agrupador:

SAT Grouping Code
=================

The *SAT Grouping Codes* are the accounts of the Anexo 24, which map the chart
of
each company to a common one.

Move
====

The `Account Move <account:model-account.move>` stores the payment form, the
bank accounts and the check number of a payment.
They do not change the accounting, so they can be modified after posting.
The payment forms that are not on the catalog of the Anexo 24, such as the debit
cards, are reported as *99 - Others*, and the banks that are not on it as *999*.

.. _wizard-account.mx.electronic:

Electronic Accounting
=====================

The *Electronic Accounting* wizard generates the files.
The structure of each one is in :file:`contabilidad.py`, which does not depend
on
the database.
