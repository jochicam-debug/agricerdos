"""
Entrypoint humano del proyecto (``python app.py``).

El paquete ``app/`` sigue siendo la factoría Flask; este módulo solo construye y
expone la instancia WSGI. Para producción sigue siendo válido ``wsgi:application``.

Nota: ``import app`` resuelve al *paquete* ``app/``, no a este archivo; para
Flask CLI en desarrollo: ``flask --app app.py run`` o ejecutar este archivo.
"""
from __future__ import annotations

import os

from app.factory import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("FLASK_RUN_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_RUN_PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "").lower() in ("1", "true", "yes")
    app.run(host=host, port=port, debug=debug)
