"""
Pytest: por defecto omite la verificación estricta de esquema al importar la app,
para entornos sin BD completa. Smoke tests con PostgreSQL real pueden forzar la
verificación desactivando ``AGRICERDOS_SKIP_SCHEMA_CHECK``.
"""
from __future__ import annotations

import os

os.environ.setdefault("AGRICERDOS_SKIP_SCHEMA_CHECK", "1")
