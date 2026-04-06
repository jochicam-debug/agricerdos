"""
Formulario de edición de terminación: normalización de columnas y dict para plantilla.
"""
from __future__ import annotations

import pandas as pd


def normalizar_columnas_terminacion_editar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = (
        df.columns.str.strip()
        .str.lower()
        .str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("utf-8")
        .str.replace(" ", "_")
    )
    return df


def build_evento_for_editar_template(df: pd.DataFrame) -> dict:
    """Mismas claves legacy que ``editar_terminacion.html`` (snake + títulos con espacios)."""
    evento = df.iloc[0].to_dict()
    evento.setdefault("Fecha ingreso", evento.get("fecha"))
    evento.setdefault("Cantidad", evento.get("cantidad"))
    evento.setdefault("Peso tropa", evento.get("peso_tropa"))
    evento.setdefault("Pista", evento.get("pistas"))
    evento.setdefault("Observaciones", evento.get("observaciones"))
    return evento
