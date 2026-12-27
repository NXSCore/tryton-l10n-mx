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

.. _Giving a discount:

Giving a discount
=================

On the line of the invoice, fill in the :guilabel:`Price before Discount` and
the :guilabel:`Discount`: the unit price is computed.
The CFDI shows the price before the discount and the discount, and the taxes
are computed on the net amount, like on the invoice.
The accounting only has the net amount.

A line with a negative amount is also reported as a discount, shared between
the other lines with the same taxes.

If the module *Sale Discount* is activated, the invoices take the discount of
the sales.

.. _Issuing a global invoice:

Issuing a global invoice
========================

By default each sale to the general public has its own CFDI.
To report them together, set the :guilabel:`Global Invoice Periodicity` on the
company.
From then on, their invoices are posted without being stamped and wait *In
Global Invoice*.
Uncheck :guilabel:`Include in Global Invoice` on an invoice to stamp it alone.

At the end of the period, use
:menuselection:`Financial --> Invoices --> Global Invoices --> Create Global
Invoice`, review the draft and use the :guilabel:`Stamp` button.
The SAT asks to issue it within 24 hours after the end of the period.
There is one for each currency.

* A return of a sale that is not reported yet is subtracted from it.
  Afterwards, the credit note has its own CFDI related to the global invoice.
* If a customer asks for the CFDI of a sale that is already reported, credit it
  and create a new invoice for the customer.
  Or cancel the global invoice with the reason 04, cancel the invoice of the
  sale, and create the global invoice again: it replaces the cancelled one.
* The bimonthly periodicity is only for the regime 621.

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
