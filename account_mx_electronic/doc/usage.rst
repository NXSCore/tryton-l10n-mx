*****
Usage
*****


.. _Recording the fiscal folio of the suppliers:

Recording the fiscal folio of the suppliers
===========================================

Fill in the :guilabel:`Supplier Fiscal Folio` of the supplier invoices.
It is reported with the journal entries.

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

.. note::

   The journal entries include the CFDIs but not the bank data of checks and
   transfers.
