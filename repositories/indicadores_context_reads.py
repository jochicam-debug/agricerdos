"""
Lecturas SQL crudas para ``services.indicadores_context``.

Solo ``SELECT *`` vía ``pandas.read_sql_query``; sin filtrar, renombrar ni coaccionar
tipos aquí (eso sigue en el servicio). La tabla de IA se resuelve siempre con
``utils.repro_normalization.read_inseminacion_dataframe`` (inseminaciones vs inseminacion).
"""
from __future__ import annotations

import pandas as pd

from utils.repro_normalization import read_inseminacion_dataframe


def read_nacimientos_df(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM nacimientos", conn)


def read_inseminacion_df(conn) -> pd.DataFrame:
    return read_inseminacion_dataframe(conn)


def read_objetivos_df(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM objetivos", conn)
