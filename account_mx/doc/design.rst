******
Design
******

The *Mexican Account Module* introduces or extends the following concepts:

Tax
===

The `Tax <account:model-account.tax>` has an :guilabel:`Account when Paid`.
If it is empty, the tax is neither transferred nor reported.

.. _model-account.mx.tax_cash:

Tax Collected or Paid
=====================

The *Tax Collected or Paid* stores the base and the amount of each invoice tax
for
each payment date.
It is computed from the payments of the invoice: the difference between what
was
paid and what was already transferred is posted, so it can be processed any
number of times.

* The credit notes that settle an invoice transfer their own taxes, so both
  offset each other.
* If the period of the payment is closed, the move uses the current date.
* The taxes of invoices in foreign currency use the exchange rate of the
  payment.
  The difference with the amount posted by the invoice reduces the currency
  exchange gain or loss of the payment, because it is not of the company.
* An invoice and the credit note that settles it use the rate of the invoice.
* A write-off counts as a payment.

.. seealso::

   The *Account Tax Cash Module* reports the tax codes on a cash basis, but
   does
   not post the transfer between accounts used in Mexico.

.. _wizard-account.mx.diot:

DIOT
====

The *DIOT* wizard generates the batch file of the informative return of
operations with third parties, from the taxes paid to suppliers.
The layout is in :file:`diot_txt.py`, which does not depend on the database.

* The *DIOT Concept* of each tax sets the field where it is reported, and the
  *VAT Crediting* the section of its amount.
* The taxes of the credit notes are returns, and the VAT is net of them.
* The *Operation Type* comes from the invoice, or from its supplier.
