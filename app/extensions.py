"""Extensiones Flask compartidas (evitar ciclos: no importar la factory aquí)."""
from __future__ import annotations

from extensions.csrf_ext import csrf

__all__ = ["csrf"]
