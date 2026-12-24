"""Servidor Tryton de un solo hilo para el demo con SQLite.

`trytond` arranca werkzeug con threaded=True, pero el backend SQLite comparte
una sola conexión por base: si el cliente web lanza varias peticiones a la
vez (como al iniciar sesión) SQLite las rechaza y el servidor responde 503.
Atender una petición a la vez lo evita.  Con PostgreSQL use `trytond`.

Uso: python serve.py trytond.conf [base ...]
"""
import logging
import sys

from trytond import config

conf_file, databases = sys.argv[1], sys.argv[2:]
config.update_etc(conf_file)
logging.basicConfig(
    level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
# Registrar el motivo de cualquier respuesta 503 (DatabaseOperationalError)
logging.getLogger('trytond.wsgi').setLevel(logging.DEBUG)

from trytond.pool import Pool  # noqa: E402
from trytond.wsgi import app  # noqa: E402
from werkzeug.serving import run_simple  # noqa: E402

Pool.start()
for name in databases:
    Pool(name).init()

hostname, port = config.split_netloc(config.get('web', 'listen'))
print("Tryton en http://%s:%s/ (un solo hilo)" % (hostname, port), flush=True)
run_simple(hostname, port, app, threaded=False, processes=1)
