*****
Usage
*****


.. _Consulting a financial statement:

Consulting a financial statement
================================

Open one of the statements from
:menuselection:`Financial --> Reporting --> Financial Statements` and choose
the
dates.
The result of the period can be compared with another one.
Open a line to get its moves.

From the list, the statement can be printed or exported to a spreadsheet.
Check :guilabel:`Detail Accounts` to include the accounts of each line.
The statement of changes in equity prints one column for each component; the
list
displays only the total.

.. _Customizing a financial statement:

Customizing a financial statement
=================================

The statements are defined in
:menuselection:`Financial --> Configuration --> General Account --> Financial
Statements`.
They can be modified, but it is better to duplicate them and set the
:guilabel:`Company` on the copy, which is then proposed instead of the
original.

Each line is a title, an amount from accounts or a formula:

* The accounts are chosen by SAT grouping code, for example
  ``101-103, 105, !105.02``.
  Specific accounts can be added.
* The formulas add or subtract other lines by code, for example
  ``NREV - COGS``.

.. note::

   If an account is missing in a default statement, its amount is displayed on
   a
   separate line instead of being lost.

.. _Consulting the trial balance:

Consulting the trial balance
============================

Open :menuselection:`Financial --> Reporting --> Mexican Trial Balance`.
The balances have the sign of the nature of each account.

.. _Consulting the aged balance:

Consulting the aged balance
===========================

Open :menuselection:`Financial --> Reporting --> Mexican Aged Balance` and
choose customers or suppliers and the date.
Each line is an invoice, or a move line without invoice such as an advance.
Open it to get the document.

The payments made after the date are ignored, so the report of a past date can
be compared with the accounts of that date.
From the list, it can be printed or exported to a spreadsheet, with or without
the :guilabel:`Detail Documents`.
