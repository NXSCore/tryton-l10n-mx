*****
Usage
*****


.. _Recording the fiscal folio of the suppliers:

Recording the fiscal folio of the suppliers
===========================================

Fill in the :guilabel:`Supplier Fiscal Folio` of the supplier invoices.
It is reported with the journal entries.

.. _Completing the data of the payments:

Completing the data of the payments
===================================

When an invoice is paid, the wizard asks for the bank account of the payee if
the payment method is a check or a transfer, and for the check number.
They are stored on the :guilabel:`Payment (SAT)` tab of the move, where they can
be completed or corrected even after posting.

Fill in the same tab for the other moves of cash or banks.
For a transfer between accounts of the company, the :guilabel:`Other Bank
Account` is the destination.

.. _Generating the files:

Generating the files
====================

Open :menuselection:`Financial --> Reporting --> Electronic Accounting (SAT)`,
choose the file and the month, and download the ZIP with the name required by
the
SAT.
The module does not submit it.

* The files are validated against the schemas of the SAT.
* Only posted moves are included; there is a warning if there are drafts.
* The month 13 includes the moves of the adjustment periods of the year.

* The journal entries report how the money was received or paid on the lines
  of the accounts with grouping codes 101 and 102.
  There is a warning with the moves whose data is not complete: they are
  included without it.
* The folio ledger lists the vouchers of each journal entry.
