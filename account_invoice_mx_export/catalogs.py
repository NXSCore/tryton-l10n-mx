# This file is part of account_invoice_mx_export.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"Small customs catalogs of the SAT, version 2.0 of the complement"
import re

INCOTERM = [
    (None, ''),
    ('CFR', "CFR - Cost and Freight"),
    ('CIF', "CIF - Cost, Insurance and Freight"),
    ('CPT', "CPT - Carriage Paid To"),
    ('CIP', "CIP - Carriage and Insurance Paid To"),
    ('DAP', "DAP - Delivered at Place"),
    ('DDP', "DDP - Delivered Duty Paid"),
    ('DPU', "DPU - Delivered at Place Unloaded"),
    ('EXW', "EXW - Ex Works"),
    ('FCA', "FCA - Free Carrier"),
    ('FAS', "FAS - Free Alongside Ship"),
    ('FOB', "FOB - Free on Board"),
    ]
UNIDAD_ADUANA = [
    ('01', "Kilogram"),
    ('02', "Gram"),
    ('03', "Linear Meter"),
    ('04', "Square Meter"),
    ('05', "Cubic Meter"),
    ('06', "Piece"),
    ('07', "Head"),
    ('08', "Liter"),
    ('09', "Pair"),
    ('10', "Kilowatt"),
    ('11', "Thousand"),
    ('12', "Set"),
    ('13', "Kilowatt Hour"),
    ('14', "Ton"),
    ('15', "Barrel"),
    ('16', "Net Gram"),
    ('17', "Ten"),
    ('18', "Hundred"),
    ('19', "Dozen"),
    ('20', "Box"),
    ('21', "Bottle"),
    ('22', "Carat"),
    ('99', "Service"),
    ]
# The code of c_ClaveUnidad with the same meaning
CLAVE_UNIDAD = {
    '01': {'KGM'},
    '02': {'GRM'},
    '03': {'MTR'},
    '04': {'MTK'},
    '05': {'MTQ'},
    '06': {'H87', 'EA'},
    '07': {'HEA'},
    '08': {'LTR'},
    '09': {'PR'},
    '10': {'KWT'},
    '11': {'MIL'},
    '12': {'SET'},
    '13': {'KWH'},
    '14': {'TNE'},
    '15': {'BLL'},
    '16': {'GRM'},
    '18': {'CEN'},
    '19': {'DZN'},
    '20': {'XBX'},
    '21': {'XBO'},
    '22': {'CTM'},
    }
# Countries of the "Unión Europea" group in c_Pais of the SAT
UNION_EUROPEA = set(
    'DEU AUT BEL BGR CYP HRV DNK SVK SVN ESP EST FIN FRA GRC HUN IRL ITA LVA '
    'LTU LUX MLT NLD POL PRT GBR CZE ROU SWE'.split())
# Formats of c_Pais
CODIGO_POSTAL = {
    'CAN': re.compile(r'[A-Z][0-9][A-Z] [0-9][A-Z][0-9]'),
    'USA': re.compile(r'[0-9]{5}(-[0-9]{4})?'),
    }
REGISTRO_TRIBUTARIO = {
    'CAN': re.compile(r'[0-9]{9}'),
    'USA': re.compile(r'[0-9]{9}'),
    }
# States whose code at the SAT is not the one of ISO 3166-2
ESTADO = {
    'CA-NU': 'UN',
    }
