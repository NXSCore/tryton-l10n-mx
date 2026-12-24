# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Genera un CSD de prueba (autofirmado) con la misma forma que los del SAT.

NO sirve para timbrar con un PAC real: para eso use los CSD de pruebas que
publica el SAT (p. ej. EKU9003173C9) o los de su PAC.
"""
import datetime as dt

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

NO_CERTIFICADO = '30001000000500003416'


def create_test_csd(rfc='EKU9003173C9', name='ESCUELA KEMPER URGATE',
        password='12345678a'):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, name),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, name),
            x509.NameAttribute(NameOID.X500_UNIQUE_IDENTIFIER, '%s / ' % rfc),
            ])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(int(NO_CERTIFICADO.encode('ascii').hex(), 16))
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=4 * 365))
        .sign(key, hashes.SHA256()))
    cer_der = cert.public_bytes(serialization.Encoding.DER)
    key_der = key.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password.encode('utf-8')))
    return cer_der, key_der, password


def sat(catalog, code, config=None):
    "Registro del catálogo SAT (proteus)"
    from proteus import Model
    if catalog == 'c_ClaveProdServ':
        Model_ = Model.get('mx.sat.prodserv', config=config)
        domain = [('code', '=', code)]
    elif catalog == 'c_ClaveUnidad':
        Model_ = Model.get('mx.sat.unidad', config=config)
        domain = [('code', '=', code)]
    elif catalog == 'c_CodigoPostal':
        Model_ = Model.get('mx.sat.codigo_postal', config=config)
        domain = [('code', '=', code)]
    else:
        Model_ = Model.get('mx.sat.code', config=config)
        domain = [('catalog', '=', catalog), ('code', '=', code)]
    record, = Model_.find(domain)
    return record
