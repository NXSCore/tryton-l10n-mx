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
