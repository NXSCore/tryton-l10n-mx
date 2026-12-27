*****
Setup
*****

.. _Loading the tariff codes:

Loading the tariff codes
========================

The wizard that updates the SAT catalogs also loads the tariff codes, with
their customs unit.
They are in :menuselection:`Financial --> Configuration --> General Account -->
SAT Catalogs --> Tariff Codes`.

Setting the company
===================

* Its address needs street, country and a postal code of the SAT catalog, from
  which the state and the municipality are taken.
* A natural person needs its :guilabel:`CURP`.

Setting the products
====================

Each product needs a code and a :guilabel:`Tariff Code` of 10 digits.
The quantity is converted to the unit of the tariff code if a unit of the same
category has the equivalent SAT unit code, for example from grams to kilograms.
Otherwise set the :guilabel:`Customs Quantity` of one unit of the product, such
as its net weight in kilograms.

The services, like the freight, use a unit with the SAT unit code ``E48`` and
have no tariff code.

Setting the customers
=====================

* Set the :guilabel:`CFDI Recipient Type` to *Foreign without RFC*.
* Add the tax identifier of the country.
* Its address needs street, postal code and country.
  The subdivision is required for the United States and Canada, with its ISO
  code.
