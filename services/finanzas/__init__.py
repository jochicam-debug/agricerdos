"""Capa de dominio/servicios de finanzas (consumida por ``routes.finanzas``)."""
from __future__ import annotations

from . import domain, pdf_service, use_cases, ventas_page

__all__ = ["domain", "pdf_service", "use_cases", "ventas_page"]
