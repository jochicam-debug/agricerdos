"""
Pares de eventos de nacimiento marcados como "ignorados" en el aviso de intervalo mínimo.
Persistencia en JSON junto a la app (misma carpeta que app.py).
"""
from __future__ import annotations

import json
import os
from typing import Any


def ignorados_json_path() -> str:
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(base), "nacimientos_conflictos_intervalo_ignorados.json")


def _norm_id(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v != v:
        return ""
    s = str(v).strip()
    if not s or s.lower() == "nan":
        return ""
    return s


def load_ignorados_pairs() -> set[tuple[str, str]]:
    path = ignorados_json_path()
    if not os.path.isfile(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        pairs = data.get("pares") or []
        out: set[tuple[str, str]] = set()
        for p in pairs:
            if not isinstance(p, dict):
                continue
            a = _norm_id(p.get("id_anterior"))
            b = _norm_id(p.get("id_siguiente"))
            if a and b:
                out.add((a, b))
        return out
    except Exception:
        return set()


def save_append_pair(id_anterior: str, id_siguiente: str) -> None:
    a = _norm_id(id_anterior)
    b = _norm_id(id_siguiente)
    if not a or not b:
        raise ValueError("Se requieren id_anterior e id_siguiente.")
    s = load_ignorados_pairs()
    s.add((a, b))
    path = ignorados_json_path()
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    pares = [{"id_anterior": x, "id_siguiente": y} for x, y in sorted(s)]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"pares": pares}, f, ensure_ascii=False, indent=2)


def filtrar_conflictos_ignorados(conflictos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ig = load_ignorados_pairs()
    if not ig:
        return conflictos
    out: list[dict[str, Any]] = []
    for c in conflictos:
        a = _norm_id(c.get("id_anterior"))
        b = _norm_id(c.get("id_siguiente"))
        if a and b and (a, b) in ig:
            continue
        out.append(c)
    return out
