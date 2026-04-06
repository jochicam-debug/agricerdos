"""Lectura de inseminaciones para estadísticas de días caídos (PostgreSQL)."""

import pandas as pd

from utils.repro_normalization import read_inseminacion_dataframe


def _pg_permiso_denegado(exc):
    msg = str(exc).lower()
    return "permiso denegado" in msg or "permission denied" in msg


def _df_inseminaciones_dias_caidos_vacia():
    return pd.DataFrame(columns=["madre", "fecha_inseminacion", "fecha_parto"])


def _normalizar_df_inseminaciones_dias_caidos(df_ins):
    """Devuelve (dataframe listo, None) o (None, mensaje error 400)."""
    df_ins = df_ins.copy()
    df_ins.columns = df_ins.columns.str.strip().str.lower().str.replace(" ", "_")
    if "madre" not in df_ins.columns:
        return None, "La tabla de inseminaciones debe incluir la columna 'madre'."
    if "fecha" not in df_ins.columns and "fecha_date" not in df_ins.columns:
        return None, "La tabla de inseminaciones debe incluir la columna 'fecha' o 'fecha_date'."
    # Misma regla que repro_normalization: preferir fecha tipada si 'fecha' viene vacía.
    if "fecha_date" in df_ins.columns:
        fd = pd.to_datetime(df_ins["fecha_date"], errors="coerce")
        if "fecha" in df_ins.columns:
            ff = pd.to_datetime(df_ins["fecha"], errors="coerce")
            df_ins["fecha_inseminacion"] = fd.where(fd.notna(), ff)
        else:
            df_ins["fecha_inseminacion"] = fd
    else:
        df_ins["fecha_inseminacion"] = pd.to_datetime(df_ins["fecha"], errors="coerce")
    df_ins = df_ins[df_ins["fecha_inseminacion"].notna()].copy()
    if "fecha_parto" in df_ins.columns:
        df_ins["fecha_parto"] = pd.to_datetime(df_ins["fecha_parto"], errors="coerce")
    else:
        df_ins["fecha_parto"] = pd.NaT
    return df_ins, None


def leer_inseminaciones_dias_caidos(conn):
    """
    Usa ``read_inseminacion_dataframe`` (misma resolución de tabla que indicadores/madres).
    Solo PostgreSQL. Devuelve (df_ins, aviso_usuario_o_None).
    """
    try:
        df = read_inseminacion_dataframe(conn)
    except Exception as e:
        if _pg_permiso_denegado(e):
            return (
                _df_inseminaciones_dias_caidos_vacia(),
                (
                    "PostgreSQL denegó leer la tabla de inseminaciones. Ejecutá como superusuario: "
                    "GRANT SELECT ON TABLE inseminaciones TO <PGUSER>; (sustituí por tu PGUSER)."
                ),
            )
        raise

    if df.empty and len(df.columns) == 0:
        return (
            _df_inseminaciones_dias_caidos_vacia(),
            "No se encontró tabla «inseminaciones» ni «inseminacion» en PostgreSQL.",
        )

    out, err = _normalizar_df_inseminaciones_dias_caidos(df)
    if err:
        return _df_inseminaciones_dias_caidos_vacia(), err
    return out, None
