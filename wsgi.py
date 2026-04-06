"""
WSGI entrypoint (Waitress: ``waitress-serve --call wsgi:application``, etc.).

Definir en el entorno: FLASK_ENV=production, SECRET_KEY, PGPASSWORD, ...
Ver .env.example y docs/SECURITY_PRODUCTION.md
"""
from app import app as application
