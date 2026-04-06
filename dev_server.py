"""
Servidor de desarrollo (sustituye ``python app.py`` tras mover la app al paquete ``app/``).

Uso: python dev_server.py
"""
from __future__ import annotations

from app.main import run_dev

if __name__ == "__main__":
    run_dev()
