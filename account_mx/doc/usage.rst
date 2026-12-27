*****
Usage
*****


.. _Paying invoices:

Paying invoices
===============

The invoices post the VAT as not collected (209.01.000) or pending
payment (119.01.000).
When a payment is registered, a move transfers the corresponding part to the
collected (208.01.000) or paid
(118.01.000) account.
If the payment is removed from the invoice, the opposite move is posted.

.. _Declaring the taxes:

Declaring the taxes
===================

The :menuselection:`Financial --> Reporting --> Taxes Collected and Paid`
report gives the base and the amount of each tax for a period.

.. _Generating the DIOT:

Generating the DIOT
===================

The :menuselection:`Financial --> Reporting --> DIOT (SAT)` wizard generates
the file with the operations with suppliers paid in a month, from 2025.
Before using it:

#. Set the :guilabel:`Operation Type (DIOT)` of the suppliers.
   A national supplier without it is reported as *85 - Others*.
   It can be different on each invoice.
#. The foreign suppliers without RFC need the *Foreign without RFC* recipient
   type, a tax identifier, and a country on the address of the invoice.
#. If the chart was created with a previous version, update it from its
   template to set the :guilabel:`DIOT Concept` of the taxes.
#. If the purchases are from the southern border region, change the concept of
   the VAT of 8%.
#. If the VAT is creditable in proportion, or not creditable, set it on the
   :guilabel:`VAT Crediting (DIOT)` of the tax.
   The proportion is entered on the wizard.

The returns that exceed the payments of the month are not included in the file:
the wizard shows a warning.
The purchases without any tax are not reported.

.. note::

   The file always states that the vouchers were given tax effects (``01``).
   Change it if that is not the case.
