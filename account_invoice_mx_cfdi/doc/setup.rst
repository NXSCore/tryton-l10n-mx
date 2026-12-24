*****
Setup
*****


.. _Set the encryption key:

Set the encryption key
======================

The key of the digital seal certificate (CSD) and the passwords are stored
encrypted.
Before entering them, generate a key:

.. code-block:: bash

   python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'

And set it in the `configuration <config-account_invoice_mx_cfdi.fernet_key>`.

.. warning::

   Keep a copy of the key outside of the server.
   Without it the certificate and the passwords must be entered again.

.. _Load the SAT catalogs:

Load the SAT catalogs
=====================

The module includes a copy of the catalogs of the Anexo 20.
To load them, use the
:menuselection:`Financial --> Configuration --> SAT Catalogs --> Update SAT
Catalogs`
wizard.
It can also download the latest version published by the SAT, or read a file.

.. _Set up the company:

Set up the company
==================

On the company, fill in the :guilabel:`CFDI Mexico` tab:

* The tax regime and the postal code of the place of issue.
* The CSD: the :file:`.cer` and :file:`.key` files and the password.
* The PAC, which stamps the CFDI, with its user and password.
  :guilabel:`PAC in Test Mode` uses the test environment of Finkok.
  The *Demo* PAC works without connection, but its stamps have no fiscal
  validity.

The RFC is the identifier of type *Mexican Tax Number* of the party of the
company.

To be able to cancel CFDIs, check also :guilabel:`Cancel Customer Invoice` on
the company.

.. _Set up the accounting:

Set up the accounting
=====================

* Set the tax rounding to :guilabel:`Per Line` in the accounting configuration,
  which is how the SAT validates the amounts.
* On each tax, set the :guilabel:`SAT Tax` and the
  :guilabel:`SAT Factor Type`.
  A tax with a negative rate is reported as withholding.
  Check :guilabel:`Local Tax` for state taxes, like the lodging tax.
* On each product and unit of measure, set the SAT code.
* On each invoice payment method, set the :guilabel:`SAT Payment Form`.

.. note::

   The *Mexican Account Module* creates the taxes with their SAT codes.

.. _Set up the customers:

Set up the customers
====================

Each customer needs an RFC, a tax regime, a CFDI use and an address with postal
code.
If it does not have an RFC, set the :guilabel:`CFDI Recipient Type` to
*General Public* or *Foreign*.
