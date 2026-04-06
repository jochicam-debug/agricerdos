"""
Registro explícito de rutas HTTP sobre ``gestion_bp``.

Los módulos ``routes.alertas`` y ``routes.gestion`` declaran handlers con
``@gestion_bp.route``. Importarlos aquí (una sola vez) evita depender del orden
de imports en ``routes.__init__`` sin efecto colateral documentado.

Llamar :func:`register_gestion_blueprint_routes` después de que exista
``gestion_bp`` (ver ``routes/__init__.py``).
"""
from __future__ import annotations


def register_gestion_blueprint_routes() -> None:
    import routes.alertas  # noqa: F401
    import routes.gestion  # noqa: F401
