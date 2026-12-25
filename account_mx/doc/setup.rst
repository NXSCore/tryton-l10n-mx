*****
Setup
*****


.. _Create the chart of accounts:

Create the chart of accounts
============================

#. Load the SAT catalogs first, so the taxes get their codes.
#. Use the `Create Chart of Accounts from Template
   <account:wizard-account.create_chart>` wizard and choose *Plan de cuentas de
   México (código agrupador del SAT)*.

If the chart was created before the catalogs, update it from the template.

To add an account, for example for a bank, use the last segment of the number,
like ``102.01.001`` below ``102.01.000``, and set its
:guilabel:`SAT Grouping Code`.

.. note::

   The names of the accounts and taxes are in Spanish, as published by the SAT.

.. _Activate the taxes:

Activate the taxes
==================

The usual taxes are active: VAT of 16%, 8%, 0% and exempt, and the common
withholdings.
The others are created inactive, so each company activates those it uses:
excise (IEPS), local taxes such as lodging by state, and special withholdings.
Search for the inactive ones in the list of taxes.

Updating the chart keeps the taxes activated or deactivated by the company.

.. warning::

   Check the rates with an accountant before using them.
   The local rates change every year.
