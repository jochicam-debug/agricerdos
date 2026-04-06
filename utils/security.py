"""
Utilidades de seguridad HTTP (redirecciones, etc.).
"""
from __future__ import annotations


def safe_redirect_target(target: str | None, max_len: int = 2048) -> str | None:
    """
    Evita open-redirect: solo rutas relativas del mismo sitio.

    Acepta ``/ruta`` o ``/ruta?query=...``; rechaza URLs absolutas, ``//evil``,
    saltos de línea y rutas excesivamente largas.
    """
    if not target or not isinstance(target, str):
        return None
    t = target.strip()
    if len(t) > max_len:
        return None
    if "\n" in t or "\r" in t:
        return None
    if not t.startswith("/"):
        return None
    if t.startswith("//"):
        return None
    return t
