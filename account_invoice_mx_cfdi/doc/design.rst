******
Design
******

The *Account Invoice Mexican CFDI Module* introduces the following concepts:

.. _model-mx.cfdi.pago:

Payment Complement
==================

The *Payment Complement* reports to the SAT the payments received for invoices
paid in installments or later.
It groups the invoices paid by the same move.
Its amount comes from the move, converted at the exchange rate used to post it.

.. _model-mx.cfdi.global:

Global Invoice
==============

The *Global Invoice* is the CFDI that reports the sales to the general public
of a period.
It has no accounting: each sale is an invoice with its own move, linked to it.
When it is cancelled its sales are released to be reported again.
Its amounts are the sum of those of the invoices, so there is a line for each
sale, or for each line of the sale if the rounding of its taxes is out of the
tolerance of the SAT.

.. _model-mx.sat.code:

SAT Catalog Code
================

The *SAT Catalog Codes* store the small catalogs of the SAT, such as the tax
regimes, the CFDI uses and the payment forms.
The larger ones have their own model: products and services, units and postal
codes.
The validity dates are checked when an invoice is stamped.

Stamping
========

The XML is sealed and stored when the invoice is posted, and it is sent to the
PAC by a task of the queue in another transaction.
A stamp can not be undone, so the PAC is never called from a transaction that
can still fail.
