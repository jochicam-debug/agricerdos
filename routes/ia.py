"""
Router IA (Ollama + reglas + hints de rutas internas + fallback).

No registra rutas HTTP propias en esta versión; `register_ia_routes(app)` queda
como ancla del Paso 2. Las funciones públicas `classify` y `call_routes_first`
se reexportan desde `app` para compatibilidad (`from app import classify`).
"""
from __future__ import annotations

import json
import os
import re
from calendar import monthrange
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import requests
from flask import current_app

from services.sql_query import _infer_period_from_text, _strip

APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:5000")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "127.0.0.1")
OLLAMA_PORT = int(os.getenv("OLLAMA_PORT", "11434"))
OLLAMA_URL = f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/api"
LLM_MODEL = os.getenv("LLM_ROUTER_MODEL", "llama3.1:8b")
USE_LLM = True

# JSON api_resumen_bp (GET, query start_date/end_date; periodo: desde/hasta; sin fechas = 30 días):
#   /api/nacimientos/resumen
#   /api/finanzas/resumen
#   /api/terminacion/resumen
#   /api/destete/resumen
DEFAULT_ROUTE_HINTS: Dict[str, List[str]] = {
    "nacimientos": [
        "/api/nacimientos/resumen",
        "/api/nacimientos/destetados_semanal",
    ],
    "inseminaciones": ["/api/inseminaciones/resumen"],
    "terminacion": ["/api/terminacion/resumen"],
    "destete": ["/api/destete/resumen"],
    "recria": ["/api/recria/resumen"],
    "poblacion": ["/api/poblacion/resumen"],
    "mortalidad": ["/api/mortalidad/resumen"],
    "finanzas": ["/api/finanzas/resumen"],
}

HELP_CLASSIFY_RESPONSE: Dict[str, Any] = {
    "stage": "help",
    "metric": None,
    "start_date": None,
    "end_date": None,
    "filters": {},
    "respuesta": (
        "Puedo consultarte datos de nacimientos, inseminaciones, destete, recría, "
        "terminación, finanzas y población. "
        "Preguntame por ejemplo: ¿cuántos nacidos tuve en marzo?"
    ),
}

MESES_ES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def _ollama_alive(timeout: float = 1.5) -> bool:
    try:
        r = requests.get(f"{OLLAMA_URL}/version", timeout=timeout)
        return r.ok
    except requests.RequestException:
        return False


def _route_hints() -> Dict[str, List[str]]:
    d = dict(DEFAULT_ROUTE_HINTS)
    d.update(current_app.config.get("ROUTE_HINTS", {}))
    return d


def _month_span_from_text(q: str) -> Optional[Tuple[str, str]]:
    s = _strip(q)
    m = re.search(
        r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)(?:\s+de\s+)?(\d{4})?",
        s,
    )
    if not m:
        return None
    mes = MESES_ES[m.group(1)]
    if m.group(2):
        anio = int(m.group(2))
    else:
        hoy = date.today()
        anio = hoy.year if mes <= hoy.month else hoy.year - 1
    start = date(anio, mes, 1).isoformat()
    end = date(anio, mes, monthrange(anio, mes)[1]).isoformat()
    return start, end


# (Se mantiene por compatibilidad; ya no lo usamos para meses)
def _infer_days_from_text(q: str) -> Optional[int]:
    p = _strip(q)
    dias = None
    m = re.search(r"ultim[oa]s?\s+(\d{1,3})\s*dias?", p)
    dias = int(m.group(1)) if m else dias
    m = re.search(r"ultim[oa]s?\s+(\d{1,2})\s*semanas?", p)
    dias = int(m.group(1)) * 7 if m else dias
    m = re.search(r"ultim[oa]s?\s+(\d{1,2})\s*meses?", p)
    dias = int(m.group(1)) * 30 if m else dias
    return dias


ROUTER_SCHEMA = """
Devuelve SOLO JSON. Campos:
- stage: uno de ["nacimientos","inseminaciones","terminacion","destete","recria","poblacion","mortalidad","finanzas"]
- metric: texto breve (ej: "destetados", "nacidos_vivos", "cantidad", "peso_total", "neto")
- start_date: "YYYY-MM-DD" o null
- end_date: "YYYY-MM-DD" o null
- filters: objeto opcional
"""


def _classify_with_llm(q: str) -> Optional[Dict]:
    if not USE_LLM or not _ollama_alive():
        return None
    prompt = "Eres un parser de intención. " + ROUTER_SCHEMA + "\nPregunta:\n" + q + "\n\nJSON:"
    try:
        j = requests.post(
            f"{OLLAMA_URL}/generate",
            json={
                "model": LLM_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.1, "num_ctx": 1024, "num_predict": 256},
            },
            timeout=60,
        ).json()
        raw = (j.get("response") or "").strip()
        raw = raw[raw.find("{") : raw.rfind("}") + 1]
        return json.loads(raw)
    except Exception:
        return None


def _classify_with_rules(q: str) -> Dict:
    s = _strip(q)

    # ✅ help / saludos (antes que todo)
    if re.search(
        r"\b(ayuda|help|como usar|que podes hacer|qué podés hacer|hola|buenas|buenos dias|buen día|buenas tardes|buenas noches)\b",
        s,
    ):
        return {"stage": "help", "metric": None, "start_date": None, "end_date": None, "filters": {}}

    if re.search(r"\b(insemin|inseminar|inseminaron|inseminadas|inseminados)\b", s) or re.search(
        r"\b(servici|monta|cubric)\w*", s
    ):
        stage = "inseminaciones"
    elif any(k in s for k in ["terminacion", "terminación", "engorde", "faena", "tropa"]):
        stage = "terminacion"
    elif "destete" in s or "destetad" in s:
        stage = "destete"
    elif "recria" in s or "recría" in s:
        stage = "recria"
    elif "poblacion" in s or "población" in s or "stock" in s:
        stage = "poblacion"
    elif "mortalidad" in s or "muertes" in s:
        stage = "mortalidad"
    elif any(k in s for k in ["ingreso", "egreso", "gasto", "saldo", "resultado", "neto"]):
        stage = "finanzas"
    else:
        stage = "nacimientos"

    metric = None
    if "destet" in s:
        metric = "destetados"
    if "nacidos" in s:
        metric = metric or "nacidos_vivos"
    if "peso" in s:
        metric = metric or "peso_total"
    if "stock" in s:
        metric = metric or "stock"
    if "neto" in s or "saldo" in s:
        metric = "neto"

    return {"stage": stage, "metric": metric, "start_date": None, "end_date": None, "filters": {}}


def classify(q: str) -> Dict:
    rules = _classify_with_rules(q)
    if rules.get("stage") == "help":
        return dict(HELP_CLASSIFY_RESPONSE)

    llm = _classify_with_llm(q)
    parsed = llm or rules

    # regla manda sobre stage si el llm se va de tema
    if rules["stage"] not in (None, "nacimientos") and parsed.get("stage") != rules["stage"]:
        parsed["stage"] = rules["stage"]

    parsed.setdefault("metric", rules.get("metric"))
    parsed.setdefault("filters", {})

    # ✅ PRIORIDAD 1: mes explícito ("enero 2026") PISA todo (incluido LLM)
    span = _month_span_from_text(q)
    if span:
        parsed["start_date"], parsed["end_date"] = span
        return parsed

    # ✅ PRIORIDAD 2: rolling explícito ("últimos 5 meses / 8 semanas / 30 días") PISA todo (incluido LLM)
    rolling = _infer_period_from_text(q)
    if rolling:
        parsed["start_date"], parsed["end_date"] = rolling
        return parsed

    # si no hubo nada explícito, respetamos lo que venga del LLM / reglas
    return parsed


def _build_param_variants(parsed: Dict) -> List[Dict[str, Any]]:
    i, f = parsed.get("start_date"), parsed.get("end_date")
    base = [
        {},
        {"start_date": i, "end_date": f},
        {"desde": i, "hasta": f},
        {"fecha_desde": i, "fecha_hasta": f},
        {"inicio": i, "fin": f},
        {"periodo_ini": i, "periodo_fin": f},
    ]
    for d in base:
        for k in list(d.keys()):
            if d[k] is None:
                d.pop(k)
        d["format"] = "json"
    return base


def _normalize_stage_payload(stage: str, data: Dict) -> Optional[Dict]:
    if not isinstance(data, dict):
        return None
    d = {str(k).lower(): v for k, v in data.items()}
    out = {"stage": stage, "source": "route", "raw": data}

    # Si tu endpoint ya devuelve "ok/result", lo devolvemos directo
    if "result" in d and isinstance(d["result"], (dict, list)):
        out["result"] = d["result"]
        return out

    # Si devuelve algo plano, lo dejamos
    return out


def _try_route_json(stage: str, path: str, parsed: Dict) -> Optional[Dict]:
    url = APP_BASE_URL.rstrip("/") + path
    headers = {"Accept": "application/json, text/html;q=0.8"}
    for params in _build_param_variants(parsed):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=25)
        except requests.RequestException:
            continue
        try:
            data = r.json()
            norm = _normalize_stage_payload(stage, data)
            if norm:
                return norm
        except ValueError:
            # si vino HTML, no lo parseamos (HTML scraping es frágil)
            continue
    return None


def call_routes_first(stage: str, parsed: Dict) -> Optional[Dict]:
    for path in _route_hints().get(stage, []):
        res = _try_route_json(stage, path, parsed)  # ✅ orden correcto
        if res:
            return res
    return None


def register_ia_routes(app):
    """Reservado: el router IA no expone vistas Flask en esta extracción."""
    _ = app
