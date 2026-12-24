# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the top level of
# this repository contains the full copyright notices and license terms.
import configparser
import os

module_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
config = configparser.ConfigParser()
with open(os.path.join(module_dir, 'tryton.cfg')) as f:
    config.read_file(f)
release = config.get('tryton', 'version')
version = '.'.join(release.split('.', 2)[:2])

project = 'trytoncommunity_account_invoice_mx_cfdi'
copyright = 'NXSCore and Tryton contributors'
master_doc = 'index'
default_role = 'ref'
highlight_language = 'none'
extensions = ['sphinx.ext.intersphinx']
intersphinx_mapping = {
    'trytond': ('https://docs.tryton.org/%s/server/' % version, None),
    }
intersphinx_mapping.update({
        m: ('https://docs.tryton.org/%s/modules-%s/' % (
                version, m.replace('_', '-')), None)
        for m in config.get('tryton', 'depends').split()
        if m not in {'ir', 'res'} and '_mx' not in m})
html_theme = 'sphinx_book_theme'
html_title = 'Account Invoice Mexican CFDI Module'
