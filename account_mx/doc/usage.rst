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

.. _Importing goods and services:

Importing goods and services
============================

Services and intangibles
------------------------

The company owes the VAT of the services and intangibles from abroad, and can
credit it in the same month.
Use the tax *IVA 16% importación de servicios e intangibles* on the invoice of
the foreign supplier.
It adds the creditable VAT (119.02.000) and the VAT due (213.01.002), so the
total to pay does not change.
When the invoice is paid, both are transferred at the exchange rate of the
payment, to 118.02.000 and 213.01.001.

If the supplier is registered with the SAT and charges the Mexican VAT, use
the usual tax for purchases instead.

Goods
-----

The VAT is paid to the customs, on another invoice than that of the goods:

#. Enter the invoice of the foreign supplier without VAT.
   It is not reported on the DIOT.
#. On the invoice of the customs or of the customs broker, add a line on
   :guilabel:`Tax Lines` with the tax *IVA 16% importación de bienes
   (pedimento)*.
#. Set the :guilabel:`Base` and the :guilabel:`Amount` of the pedimento, the
   :guilabel:`Supplier of the Import` and the :guilabel:`Customs Declaration`.
   If the pedimento has more than one supplier, add a line for each.

The VAT is creditable and reported in the month when this invoice is paid.

Use *IVA exento importación* for the exempt imports.

Tax rules
---------

Set the :guilabel:`Supplier Tax Rule` of the foreign suppliers to replace the
VAT of 16% proposed by the accounts and products:

* *Importación de servicios e intangibles (IVA 16%)*
* *Importación de bienes (IVA en el pedimento)*

Both also remove the withholdings for national suppliers.
The income tax withheld from residents abroad is not included.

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
   The imports of goods are always *07* for a foreign supplier, and *08* for a
   national one.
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
