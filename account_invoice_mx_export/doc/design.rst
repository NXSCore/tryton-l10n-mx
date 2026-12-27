******
Design
******

The *Mexican Export Invoice Module* extends the following concepts:

.. _model-account.invoice:

Invoice
=======

The complement is included when the *Export* is *02*, on invoices and on their
credit notes.
The values in dollars are those of the lines before discounts, as the SAT
checks them, converted with the exchange rates of the currencies at the date of
the invoice.
The lines with the same product and tariff code are added up.

The transfers without sale (CFDI of type T) and the bill of lading complement
(*Carta Porte*) are not supported.

.. _model-mx.sat.fraccion:

Tariff Code
===========

The *Tariff Code* comes from the catalog of the SAT, with the unit in which the
goods are declared at the customs.
