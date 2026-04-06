"""
Precio pizarra Rosario (CAC/BCR): parseo, scrape, cache en disco.
Sin dependencia de Flask (solo retorno de datos para la API).
"""
from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime as dt
from pathlib import Path
from typing import Any, Optional, Tuple

import requests

_CACHE_PIZARRA: Optional[dict[str, Any]] = None
_CACHE_PIZARRA_LOCK = threading.Lock()
_PIZARRA_CACHE_FILE: Optional[Path] = None


def configure_pizarra_cache(data_dir: Path) -> None:
    """Llamar al arranque con DATA_DIR del proyecto."""
    global _PIZARRA_CACHE_FILE
    _PIZARRA_CACHE_FILE = data_dir / "pizarra_cache.json"


def parse_precio_ars(s):
    """Convierte '$254.550,00' a 254550."""
    if not s:
        return None
    s = str(s).strip().replace(" ", "")
    s = s.replace(".", "").replace(",", ".")
    try:
        return int(float(s))
    except (ValueError, TypeError):
        return None


def scrape_pizarra_bcr(fecha_str=None):
    """Scrape HTML BCR Rosario. Devuelve (trigo, maiz, soja, fecha_str)."""
    url = "https://www.cac.bcr.com.ar/es/precios-de-pizarra"
    try:
        r = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AgriCerdos/1.0",
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "es-AR,es;q=0.9",
            },
            timeout=15,
        )
        r.raise_for_status()
        html = r.text
    except Exception:
        return None, None, None, None

    precios = {}
    patrones = [
        re.compile(
            r"###\s*(Trigo|Ma[ií]z|Soja|Girasol|Sorgo)\s*[\s\S]*?\$\s*([\d.,]+)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:<[^>]+>)?\s*(Trigo|Ma[ií]z|Soja)\s*[\s\S]{0,200}?\$\s*([\d.,]+)",
            re.IGNORECASE,
        ),
    ]
    for pat in patrones:
        for m in pat.finditer(html):
            grano, imp = m.group(1), m.group(2)
            g = grano.lower().replace("í", "i").replace("ó", "o")
            if g in ("trigo", "maiz", "soja"):
                precios[g] = parse_precio_ars(imp)
        if len(precios) >= 3:
            break

    fm = re.search(r"Precios Pizarra del d[ií]a\s*(\d{1,2}/\d{1,2}/\d{4})", html, re.I)
    fecha = fm.group(1) if fm else None
    return precios.get("trigo"), precios.get("maiz"), precios.get("soja"), fecha


def load_pizarra_cache() -> None:
    global _CACHE_PIZARRA
    if _PIZARRA_CACHE_FILE is None:
        return
    if _CACHE_PIZARRA is None and _PIZARRA_CACHE_FILE.exists():
        try:
            with open(_PIZARRA_CACHE_FILE, "r", encoding="utf-8") as f:
                _CACHE_PIZARRA = json.load(f)
        except Exception:
            pass


def save_pizarra_cache(cache: dict) -> None:
    if _PIZARRA_CACHE_FILE is None:
        return
    try:
        with open(_PIZARRA_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass


def cereales_rosario_payload() -> Tuple[dict, int]:
    """
    Construye el cuerpo JSON y código HTTP para /api/cereales-rosario.
    """
    global _CACHE_PIZARRA

    load_pizarra_cache()
    trigo, maiz, soja, fecha = scrape_pizarra_bcr()
    if trigo is None and maiz is None and soja is None:
        return (
            {
                "maiz": None,
                "trigo": None,
                "soja": None,
                "maiz_var": None,
                "trigo_var": None,
                "soja_var": None,
                "fecha": None,
                "error": "No se pudieron obtener precios de la BCR",
            },
            503,
        )

    maiz_var = trigo_var = soja_var = None
    with _CACHE_PIZARRA_LOCK:
        hoy = date.today()
        fecha_parse = None
        if fecha:
            try:
                fecha_parse = dt.strptime(fecha, "%d/%m/%Y").date()
            except Exception:
                pass
        cache = _CACHE_PIZARRA
        if cache and cache.get("fecha") and fecha_parse:
            try:
                cf = dt.strptime(cache["fecha"], "%d/%m/%Y").date()
                if cf < fecha_parse:

                    def v(h, a):
                        return (
                            round((h - a) / a * 100, 1)
                            if h and a and a != 0
                            else None
                        )

                    maiz_var = v(maiz, cache.get("maiz"))
                    trigo_var = v(trigo, cache.get("trigo"))
                    soja_var = v(soja, cache.get("soja"))
            except Exception:
                pass
        nuevo_cache = {
            "maiz": maiz,
            "trigo": trigo,
            "soja": soja,
            "fecha": fecha or hoy.strftime("%d/%m/%Y"),
        }
        _CACHE_PIZARRA = nuevo_cache
        save_pizarra_cache(nuevo_cache)

    return (
        {
            "maiz": maiz,
            "trigo": trigo,
            "soja": soja,
            "maiz_var": maiz_var,
            "trigo_var": trigo_var,
            "soja_var": soja_var,
            "fecha": fecha or hoy.strftime("%d/%m/%Y"),
        },
        200,
    )
