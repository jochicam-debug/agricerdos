import logging
import os
import subprocess
import sys
import time

logger = logging.getLogger(__name__)


def _resolve_whatsapp_worker_path() -> str | None:
    """Ruta al proceso worker de WhatsApp (subprocess)."""
    _root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    candidates = [
        os.path.join(_root, "whatsapp.py"),
        os.path.join(_root, "drivers", "whatsapp.py"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def lanzar_whatsapp():
    time.sleep(3)
    whatsapp_path = _resolve_whatsapp_worker_path()
    if not whatsapp_path:
        logger.warning(
            "No se encontró worker whatsapp.py (raíz del proyecto ni drivers/whatsapp.py)."
        )
        return
    try:
        subprocess.Popen(
            [sys.executable, whatsapp_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logger.info("whatsapp worker lanzado: %s", whatsapp_path)
    except Exception as e:
        logger.error("Error al lanzar whatsapp worker: %s", e, exc_info=True)
