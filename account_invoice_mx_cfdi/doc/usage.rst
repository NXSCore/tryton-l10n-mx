*****
Usage
*****


.. _Stamping an invoice:

Stamping an invoice
===================

When :guilabel:`CFDI Invoicing` is checked on the company, the customer
invoices
are stamped when they are posted.
The result is in the :guilabel:`CFDI` tab of the invoice:

* If the PAC does not answer, the invoice stays *To Stamp* and a scheduled task
  sends the same XML again, so the stamp is never duplicated.
* If the PAC rejects it, fix the data and use the :guilabel:`Stamp CFDI`
  button.

.. _Printing a CFDI:

Printing a CFDI
===============

The *CFDI* report prints the stamped XML with its QR code.

.. _Cancelling a CFDI:

Cancelling a CFDI
=================

Set the :guilabel:`Cancellation Reason` and cancel the invoice.
If the recipient has to accept it, the invoice stays in *Cancellation Pending*
until the SAT confirms.

.. _Reporting payments:

Reporting payments
==================

For each payment of a PPD invoice a draft is created in
:menuselection:`Financial --> Invoices --> Payment Complements`.
Review the date and the payment form, and use the :guilabel:`Stamp` button.
The installment, the balances and the taxes are computed.

The payment can be in a currency other than that of the invoices.
The one of the move is proposed: change it on the draft, or set the
:guilabel:`Payment Currency` of the payment method.
The wizard that pays the invoices always uses the currency of the invoice, so
set it on the methods of the accounts in pesos.

To correct a stamped one, cancel it and use the
:guilabel:`Prepare Payment Complements` button of the invoice.

.. note::

   Undoing a payment does not cancel its complement.
