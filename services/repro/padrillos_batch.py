"""
Actualización batch de ``padrillo`` en ``nacimientos`` cruzando con tabla de IA resuelta.

Usa ``utils.repro_normalization.read_inseminacion_dataframe`` (misma regla que madres/ficha).
"""
from __future__ import annotations

import pandas as pd

from repositories.madres_repository import fetch_nacimientos_dataframe
from utils.repro_normalization import read_inseminacion_dataframe


def actualizar_padrillos_desde_inseminacion(conn) -> int:
    """
    Para cada nacimiento sin padrillo, busca IA de la madre con diferencia 112–116 días.

    Returns
    -------
    int
        Cantidad de filas actualizadas en ``nacimientos``.
    """
    df_nac = fetch_nacimientos_dataframe(conn)
    df_ins = read_inseminacion_dataframe(conn)

    df_nac.columns = df_nac.columns.str.strip().str.lower()
    df_ins.columns = df_ins.columns.str.strip().str.lower()

    df_nac["fecha"] = pd.to_datetime(df_nac["fecha"], errors="coerce")
    df_ins["fecha"] = pd.to_datetime(df_ins["fecha"], errors="coerce")
    df_ins = df_ins[df_ins["fecha"].notna() & df_ins["madre"].notna()]

    def buscar_padrillo(fila):
        madre = str(fila.get("madre", "")).strip()
        fecha_nac = fila.get("fecha")
        padrillo_actual = str(fila.get("padrillo", "") or "").strip()

        if not madre or pd.isna(fecha_nac):
            return padrillo_actual

        if padrillo_actual != "":
            return padrillo_actual

        posibles = df_ins[df_ins["madre"].astype(str).str.strip() == madre].copy()
        if posibles.empty:
            return padrillo_actual

        posibles["dias_dif"] = (fecha_nac - posibles["fecha"]).dt.days
        posibles = posibles[(posibles["dias_dif"] >= 112) & (posibles["dias_dif"] <= 116)]

        if not posibles.empty:
            posibles = posibles.sort_values("fecha", ascending=False)
            return str(posibles.iloc[0].get("padrillo", "") or padrillo_actual)

        return padrillo_actual

    df_nac["padrillo_nuevo"] = df_nac.apply(buscar_padrillo, axis=1)

    actualizados = 0
    with conn.cursor() as cur:
        for _, fila in df_nac.iterrows():
            nuevo = str(fila.get("padrillo_nuevo", "") or "").strip()
            actual = str(fila.get("padrillo", "") or "").strip()
            id_evt = fila.get("id")

            if not id_evt:
                continue

            if nuevo != "" and nuevo != actual:
                cur.execute(
                    "UPDATE nacimientos SET padrillo = %s WHERE id = %s",
                    (nuevo, str(id_evt)),
                )
                actualizados += 1

    return actualizados
