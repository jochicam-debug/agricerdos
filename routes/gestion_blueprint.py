"""Blueprint compartido: rutas de gestión operativa y alertas registran sobre el mismo objeto."""
from __future__ import annotations

from flask import Blueprint

gestion_bp = Blueprint("gestion", __name__)
