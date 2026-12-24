*********************
Development Reference
*********************

Add a PAC
=========

A PAC is a class registered with :func:`!pac.register` that implements
``stamp``, ``cancel`` and ``status``.
The expected values are documented in :file:`pac.py`.
Raise ``PACRejected`` if the request was rejected and ``PACError`` if it can be
retried.
