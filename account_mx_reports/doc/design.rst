******
Design
******

The *Mexican Account Reports Module* introduces the following concepts:

.. _model-account.mx.statement:

Financial Statement
===================

A *Financial Statement* is a list of lines and, optionally, of columns.
The module includes:

* The statement of financial position.
* The statement of comprehensive income, by function.
* The statement of changes in equity.
* The statement of cash flows, with the indirect method.

They follow the structure of the Mexican financial reporting standards (NIF
B-6,
B-3, B-4 and B-2).
They are a starting point: the presentation and the notes required for each
company must be reviewed by an accountant.

Closing of the fiscal year
==========================

The moves of journals of type *Situation* are part of the balances but not of
the
movements of a period, so the statements of a closed year do not change.
The result not yet closed is included in the equity.

.. _model-account.mx.trial_balance:

Trial Balance
=============

The *Trial Balance* displays the opening balance, the debit, the credit and the
closing balance of the accounts, by major account or by subaccount.
