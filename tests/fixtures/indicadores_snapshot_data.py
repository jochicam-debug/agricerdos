"""
DataFrames crudos (como vendrían de ``SELECT *``) para snapshot de ``indicadores_context``.

Diseñados para ejecutarse con fecha congelada ``2025-06-15`` y ``read_sql_query`` mockeado.
"""
from __future__ import annotations

import pandas as pd

# Fecha "hoy" fija asumida por los tests de snapshot (debe coincidir con el patch en el test)
SNAPSHOT_FROZEN_TODAY = pd.Timestamp("2025-06-15")


def raw_nacimientos_fixture() -> pd.DataFrame:
    """
    Varias madres, nacidos/destetados y pesos para KPIs, lechones viables y cruce ins–nac.

    Las fechas usan formato **DD/MM/YYYY** porque ``obtener_contexto_indicadores`` parsea con
    ``dayfirst=True``; cadenas ISO ``YYYY-MM-DD`` se malinterpretan (p. ej. 2025-05-08 → ago-2025).
    """
    return pd.DataFrame(
        [
            {
                "id": 1,
                "madre": "10001",
                "fecha": "08/05/2025",
                "nacidos_vivos": 10,
                "destetados": 9,
                "peso_camada": 15.0,
                "peso_promedio": 1.5,
                "observaciones": "",
            },
            {
                "id": 2,
                "madre": "10002",
                "fecha": "18/05/2025",
                "nacidos_vivos": 8,
                "destetados": 0,
                "peso_camada": 12.0,
                "peso_promedio": 1.5,
                "observaciones": "",
            },
            {
                "id": 3,
                "madre": "10003",
                "fecha": "10/03/2025",
                "nacidos_vivos": 5,
                "destetados": 5,
                "peso_camada": 4.0,
                "peso_promedio": 0.75,
                "observaciones": "",
            },
            {
                "id": 4,
                "madre": "10004",
                "fecha": "01/06/2025",
                "nacidos_vivos": 6,
                "destetados": 5,
                "peso_camada": 9.0,
                "peso_promedio": 1.5,
                "observaciones": "",
            },
            {
                "id": 5,
                "madre": "10005",
                "fecha": "25/02/2025",
                "nacidos_vivos": 7,
                "destetados": 6,
                "peso_camada": 10.5,
                "peso_promedio": 1.5,
                "observaciones": "",
            },
        ]
    )


def raw_inseminacion_fixture() -> pd.DataFrame:
    """
    Inseminaciones alineadas con partos (110–120 d) y puntos dentro de ventanas de tasa de preñez
    respecto a 2025-06-15.
    """
    return pd.DataFrame(
        [
            {"id": 1, "madre": "10001", "fecha": "10/01/2025", "cantidad": 1},
            {"id": 2, "madre": "10002", "fecha": "12/01/2025", "cantidad": 1},
            {"id": 3, "madre": "10003", "fecha": "03/02/2025", "cantidad": 1},
            {"id": 4, "madre": "10004", "fecha": "10/02/2025", "cantidad": 1},
            {"id": 5, "madre": "10005", "fecha": "15/02/2025", "cantidad": 1},
            {"id": 6, "madre": "10006", "fecha": "25/01/2025", "cantidad": 1},
            {"id": 7, "madre": "10007", "fecha": "05/02/2025", "cantidad": 2},
            {"id": 8, "madre": "10008", "fecha": "18/02/2025", "cantidad": 1},
        ]
    )


def raw_objetivos_fixture() -> pd.DataFrame:
    """Filas que satisfacen ``objetivo()`` / ``objetivo_multi()`` del contexto."""
    rows = [
        ("nacimientos", "promedio nacidos vivos por madre", "promedio", 10.0),
        ("nacimientos", "promedio destetados por madre", "promedio", 8.0),
        ("nacimientos", "nacidos vivos", "mensual", 40.0),
        ("nacimientos", "nacidos vivos", "semanal", 25.0),
        ("nacimientos", "destetados", "mensual", 35.0),
        ("nacimientos", "eventos por mes", "mensual", 4.0),
        ("reproduccion", "inseminaciones semanales", "semanal", 5.0),
        ("reproduccion", "tasa de preñez", "semanal", 75.0),
    ]
    return pd.DataFrame(rows, columns=["seccion", "metrica", "tipo", "valor"])
