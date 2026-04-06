# DNP = Días No Productivos
#
# Definición (AgriCerdos, ciclo productivo):
# - Gestación: 114 días, lactancia: 21 días, hasta 6 días post-destete como retorno a celo esperable.
# - DNP = exceso de días entre destete y la siguiente IA respecto de esos 6 días:
#       max(0, (fecha_siguiente_ia - fecha_destete).days - 6)
# - Solo se calcula si la IA tiene parto asociado (ventana 110–117 d, si no 110–130) y hay siguiente IA tras el destete.
# - Un mismo parto (fila nacimiento) no puede asociarse a más de una IA.

from datetime import date, timedelta
from typing import List, Optional, Tuple

import pandas as pd

from utils.repro_normalization import DIAS_LACTANCIA, normalizar_madre_key

# Parámetros biológicos (DIAS_LACTANCIA definido en repro_normalization para evitar import circular)
DIAS_GESTACION = 114
DIAS_RETORNO_CELO_POST_DESTETE = 6

# Ventanas para matching IA → parto resultante (días desde IA hasta parto)
VENTANA_ESTRICTA = (110, 117)
VENTANA_AMPLIA = (110, 130)

# Alias histórico (algún código antiguo)
VENTANA_ESTRICTA_LEGACY = VENTANA_ESTRICTA
VENTANA_AMPLIA_LEGACY = VENTANA_AMPLIA


def _d(v):
    """Convierte a date o None."""
    if pd.isna(v):
        return None
    try:
        return v.date() if hasattr(v, "date") else v
    except Exception:
        return None


def _fecha_plausible_para_dnp(v) -> bool:
    """Evita DNP absurdos (p. ej. miles de días) si alguna fecha cayó en 1900 o serial mal interpretado."""
    d = _d(v)
    if not d:
        return False
    return 1990 <= d.year <= 2040


def _es_si_campo(val) -> bool:
    """Compatible con texto 'sí' y con columnas REAL (1.0) en PostgreSQL."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return False
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        try:
            return float(val) == 1.0
        except (TypeError, ValueError):
            return False
    s = str(val).strip().lower()
    return s in ("si", "sí", "s", "1", "1.0", "true", "yes", "y")


def parse_fecha_columna_ia(val):
    """
    Fecha de inseminación desde BD o texto: ISO (YYYY-MM-DD) primero; si no, DD/MM (locale habitual).
    Evita ambigüedad cuando el valor viene como string.
    Si viene como número ~35k–65k, se interpreta como serial Excel (días desde 1899-12-30).
    """
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return pd.NaT
    if isinstance(val, pd.Timestamp):
        return val.normalize()
    # Serial Excel (hojas de cálculo / importaciones antiguas)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if pd.isna(val):
            return pd.NaT
        x = float(val)
        if 30000 <= x <= 65000:
            try:
                ts = pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(round(x)))
                return ts.normalize()
            except Exception:
                return pd.NaT
    if hasattr(val, "date") and not isinstance(val, str):
        try:
            return pd.Timestamp(val).normalize()
        except Exception:
            return pd.NaT
    s = str(val).strip()
    if not s or s.lower() == "nan":
        return pd.NaT
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return pd.to_datetime(s[:10], format="%Y-%m-%d", errors="coerce")
    return pd.to_datetime(s, errors="coerce", dayfirst=True)


def _col_fecha(df):
    """Busca columna de fecha en nacimientos (fecha, fecha_nacimiento, etc)."""
    for c in df.columns:
        c2 = str(c).strip().lower().replace(" ", "").replace("_", "")
        if c2 in ("fecha", "fechanacimiento", "fechanac", "fechaparto"):
            return c
    return "fecha"


def _fecha_parto_efectiva(row, col_fecha, col_destete=None):
    """
    Obtiene la fecha de parto efectiva para una fila de nacimientos.
    Prioridad: fecha_destete - 21 (más fiable cuando fecha tiene errores) > fecha.
    """
    if col_destete and col_destete in row.index:
        d = _d(row[col_destete])
        if d:
            return d - timedelta(days=DIAS_LACTANCIA)
    p = _d(row.get(col_fecha))
    if p:
        return p
    return None


def _buscar_parto_en_ventana(nac_m, desde_idx, ia_f, vmin, vmax, col_fecha, col_destete=None):
    """Devuelve (fecha_parto, nuevo_idx) o (None, desde_idx). Para 'Llegó a parto'."""
    win_min = ia_f + timedelta(days=vmin)
    win_max = ia_f + timedelta(days=vmax)
    j = desde_idx
    while j < len(nac_m):
        row = nac_m.iloc[j]
        p = _fecha_parto_efectiva(row, col_fecha, col_destete)
        if p and p < win_min:
            j += 1
            continue
        if p and p <= win_max:
            return p, j + 1
        break
    return None, desde_idx


def normalizar_madre_texto(s) -> str:
    """trim, upper, colapsar espacios internos (cruce de madres)."""
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return ""
    return " ".join(str(s).strip().upper().split())


def _ensure_madre_num(df: pd.DataFrame) -> pd.DataFrame:
    """
    Asegura columna madre_num y madre_norm (clave de dígitos) para agrupar.
    """
    if df is None:
        return df
    if df.empty:
        d = df.copy()
        if "madre" in d.columns:
            if "madre_norm" not in d.columns:
                d["madre_norm"] = pd.Series(dtype=object)
            if "madre_num" not in d.columns:
                d["madre_num"] = pd.Series(dtype="Int64")
        return d
    d = df.copy()
    if "madre" not in d.columns:
        return d
    if "madre_norm" not in d.columns:
        d["madre_norm"] = d["madre"].map(lambda x: normalizar_madre_key(x) or "")
    if "madre_num" not in d.columns:
        def _mn(x):
            k = normalizar_madre_key(x)
            if not k:
                return pd.NA
            try:
                return int(k)
            except Exception:
                return pd.NA

        d["madre_num"] = d["madre"].map(_mn)
    return d


def _candidatos_parto_ia(
    ia_f: date,
    nac_m: pd.DataFrame,
    used_nac: set,
    vmin: int,
    vmax: int,
    col_fecha: str,
    col_destete: Optional[str],
) -> List[Tuple]:
    """
    Filas nacimiento con parto en [ia_f+vmin, ia_f+vmax], no usadas.
    Devuelve lista de (idx, fecha_parto, distancia_a_114).
    """
    win_min = ia_f + timedelta(days=vmin)
    win_max = ia_f + timedelta(days=vmax)
    target = ia_f + timedelta(days=DIAS_GESTACION)
    out = []
    for idx, row in nac_m.iterrows():
        if idx in used_nac:
            continue
        p = _fecha_parto_efectiva(row, col_fecha, col_destete)
        if not p and col_fecha in row.index:
            p = _d(row.get(col_fecha))
        if not p:
            continue
        if win_min <= p <= win_max:
            out.append((idx, p, abs((p - target).days)))
    return out


def _elegir_mejor_parto(candidatos: List[Tuple]) -> Optional[Tuple]:
    if not candidatos:
        return None
    candidatos.sort(key=lambda t: (t[2], t[1]))
    return candidatos[0]


def calcular_dnp_y_matching(df_ia: pd.DataFrame, df_nac: pd.DataFrame) -> pd.DataFrame:
    """
    Cruza inseminaciones con nacimientos.

    1) Asigna a cada IA un parto (resultado de esa gestación) en ventana 110–117 d, si no 110–130,
       elegiendo el más cercano a IA+114. Un mismo parto no se asigna a dos IA.

    2) DNP por ciclo: destete → siguiente IA (exceso sobre 6 d de celo).
       Si hubo match en nacimientos: parto y destete desde nacimientos.
       Si no: se usa fecha de parto declarada en la fila de IA (fechaparto) o, si falta, IA + 114 días.

    Si hay IA entre la IA actual y el destete (sin contar la misma), se marca dnp_inconsistencia y no DNP.

    dnp_para_lista: copia el DNP del intervalo cerrado en la fila de la siguiente inseminación (útil en listados
    filtrados por fecha, donde la IA nueva no tenía dnp_ia hasta ahora).
    """
    if df_ia.empty:
        df = df_ia.copy()
        for c in (
            "match_parto",
            "dnp_ia",
            "dnp_para_lista",
            "fecha_parto_anterior",
            "fecha_destete",
            "fecha_siguiente_ia",
            "dnp_inconsistencia",
        ):
            if c not in df.columns:
                df[c] = pd.NA if c != "dnp_inconsistencia" else False
        return df

    out = _ensure_madre_num(df_ia.copy())
    df_nac = _ensure_madre_num(df_nac.copy())

    # Fechas como texto DD/MM/YYYY: pd.to_datetime(dayfirst=False) las interpreta como US (mes/día) y rompe DNP.
    if "fecha" in out.columns:
        out["fecha"] = out["fecha"].apply(parse_fecha_columna_ia)
    for _c in ("fechaparto", "fecha_parto"):
        if _c in out.columns:
            out[_c] = out[_c].apply(parse_fecha_columna_ia)

    col_fecha_nac = _col_fecha(df_nac)
    if col_fecha_nac in df_nac.columns:
        df_nac[col_fecha_nac] = df_nac[col_fecha_nac].apply(parse_fecha_columna_ia)
    for _c in ("fecha_destete", "fechadestete"):
        if _c in df_nac.columns:
            df_nac[_c] = df_nac[_c].apply(parse_fecha_columna_ia)

    out["match_parto"] = pd.NaT
    out["dnp_ia"] = pd.NA
    out["fecha_parto_anterior"] = pd.NaT
    out["fecha_destete"] = pd.NaT
    out["fecha_siguiente_ia"] = pd.NaT
    out["dnp_inconsistencia"] = False
    out["dnp_para_lista"] = pd.NA

    if col_fecha_nac not in df_nac.columns:
        return out

    col_destete = None
    for c in ["fecha_destete", "fechadestete"]:
        if c in df_nac.columns:
            col_destete = c
            break

    df_nac2 = df_nac.copy()
    df_nac2[col_fecha_nac] = pd.to_datetime(df_nac2[col_fecha_nac], errors="coerce")
    if col_destete:
        df_nac2[col_destete] = pd.to_datetime(df_nac2[col_destete], errors="coerce")
    df_nac2["_parto_ord"] = df_nac2.apply(
        lambda r: _fecha_parto_efectiva(r, col_fecha_nac, col_destete), axis=1
    )
    df_nac2["_parto_ord"] = pd.to_datetime(df_nac2["_parto_ord"], errors="coerce")
    df_nac2 = df_nac2.sort_values(["madre_num", "_parto_ord"], kind="mergesort")

    out = out.sort_values(["madre_num", "fecha"], kind="mergesort")

    col_fp_ia = None
    for c in ("fechaparto", "fecha_parto"):
        if c in out.columns:
            col_fp_ia = c
            break

    for madre in out["madre_num"].dropna().unique():
        ia_m = out[out["madre_num"] == madre].sort_values("fecha")
        nac_m = df_nac2[df_nac2["madre_num"] == madre].sort_values(col_fecha_nac)

        used_nac: set = set()

        # --- Fase 1: asignar parto a cada IA (una fila nacimiento como máximo por IA) ---
        for idx in ia_m.index:
            ia_f = _d(ia_m.at[idx, "fecha"])
            if not ia_f:
                continue

            cand = _candidatos_parto_ia(
                ia_f, nac_m, used_nac, VENTANA_ESTRICTA[0], VENTANA_ESTRICTA[1], col_fecha_nac, col_destete
            )
            if not cand:
                cand = _candidatos_parto_ia(
                    ia_f, nac_m, used_nac, VENTANA_AMPLIA[0], VENTANA_AMPLIA[1], col_fecha_nac, col_destete
                )
            best = _elegir_mejor_parto(cand)
            if not best:
                continue
            nac_idx, parto_f, _ = best
            used_nac.add(nac_idx)
            out.at[idx, "match_parto"] = pd.to_datetime(parto_f)
            out.at[idx, "fecha_parto_anterior"] = pd.to_datetime(parto_f)

            nac_row = nac_m.loc[nac_idx]
            if col_destete and col_destete in nac_row.index:
                fd = _d(nac_row[col_destete])
                if fd:
                    destete = fd
                else:
                    destete = parto_f + timedelta(days=DIAS_LACTANCIA)
            else:
                destete = parto_f + timedelta(days=DIAS_LACTANCIA)
            out.at[idx, "fecha_destete"] = pd.to_datetime(destete)

        # Fechas IA de la madre (ordenadas)
        fechas_ia = []
        for idx in ia_m.index:
            fd = _d(ia_m.at[idx, "fecha"])
            if fd:
                fechas_ia.append((idx, fd))
        fechas_ia.sort(key=lambda x: x[1])
        solo_fechas = [x[1] for x in fechas_ia]

        # --- Fase 2: DNP por ciclo (destete → siguiente IA) ---
        for idx, ia_f in fechas_ia:
            rep = _es_si_campo(ia_m.at[idx, "repitio"] if "repitio" in ia_m.columns else None)
            abo = _es_si_campo(ia_m.at[idx, "aborto"] if "aborto" in ia_m.columns else None)
            if rep or abo:
                continue

            parto = _d(out.at[idx, "match_parto"])
            if not parto and col_fp_ia and col_fp_ia in ia_m.columns:
                fp = parse_fecha_columna_ia(ia_m.at[idx, col_fp_ia])
                if pd.notna(fp):
                    parto = _d(fp)
            if not parto:
                parto = ia_f + timedelta(days=DIAS_GESTACION)

            destete = _d(out.at[idx, "fecha_destete"])
            if not destete:
                destete = parto + timedelta(days=DIAS_LACTANCIA)

            # Inconsistencia: otra IA distinta entre esta IA y el destete del ciclo
            otras = [d for i, d in fechas_ia if i != idx and ia_f < d < destete]
            if otras:
                out.at[idx, "dnp_inconsistencia"] = True
                out.at[idx, "dnp_ia"] = pd.NA
                continue

            # Siguiente inseminación válida: primera fecha de IA > destete
            futuras = [d for d in solo_fechas if d > destete]
            if not futuras:
                out.at[idx, "dnp_ia"] = pd.NA
                continue

            siguiente = min(futuras)
            if siguiente <= destete:
                out.at[idx, "dnp_inconsistencia"] = True
                out.at[idx, "dnp_ia"] = pd.NA
                continue

            out.at[idx, "fecha_siguiente_ia"] = pd.to_datetime(siguiente)
            if not _fecha_plausible_para_dnp(destete) or not _fecha_plausible_para_dnp(siguiente):
                out.at[idx, "dnp_ia"] = pd.NA
                continue
            dias = (siguiente - destete).days
            if dias < 0 or dias > 1200:
                out.at[idx, "dnp_ia"] = pd.NA
                continue
            dnp_val = max(0, dias - DIAS_RETORNO_CELO_POST_DESTETE)
            out.at[idx, "dnp_ia"] = int(dnp_val)

    # --- Fase 3: misma cifra de DNP en la fila de la "siguiente inseminación" (intervalo ya cerrado) ---
    # Así los listados por fecha muestran el DNP en la IA reciente, no solo en la fila del ciclo anterior.
    out["dnp_para_lista"] = out["dnp_ia"].copy()
    for madre in out["madre_num"].dropna().unique():
        ia_rows = out[out["madre_num"] == madre].sort_values("fecha")
        for prev_idx in ia_rows.index:
            dnp_v = out.at[prev_idx, "dnp_ia"]
            fsig = out.at[prev_idx, "fecha_siguiente_ia"]
            if pd.isna(dnp_v) or pd.isna(fsig):
                continue
            sig_d = _d(fsig)
            if not sig_d:
                continue
            for cur_idx in ia_rows.index:
                if cur_idx == prev_idx:
                    continue
                cur_f = _d(ia_rows.at[cur_idx, "fecha"])
                if cur_f and cur_f == sig_d and pd.isna(out.at[cur_idx, "dnp_para_lista"]):
                    out.at[cur_idx, "dnp_para_lista"] = int(dnp_v)

    return out


def motivo_dnp_vacio(row: pd.Series) -> str:
    """
    Texto corto para tooltip cuando no hay DNP que mostrar; cadena vacía si sí hay valor (o repitió/abortó → 0).
    """
    rep = _es_si_campo(row.get("repitio"))
    abo = _es_si_campo(row.get("aborto"))
    if rep or abo:
        return ""
    for k in ("dnp_para_lista", "dnp_ia"):
        if k not in row.index:
            continue
        v = row.get(k)
        if pd.isna(v) or v is None:
            continue
        try:
            int(v)
            return ""
        except (TypeError, ValueError):
            continue
    if bool(row.get("dnp_inconsistencia")):
        return (
            "Inconsistencia: hay otra inseminación entre esta IA y el destete de este parto. "
            "No se calcula DNP en esta fila."
        )
    if pd.isna(row.get("fecha_siguiente_ia")):
        return (
            "Aún no hay una inseminación posterior al destete de este parto. "
            "El DNP de este ciclo aparece cuando cargás la siguiente IA."
        )
    return "No se pudo calcular DNP para esta fila."


# --- Consulta SQL optimizada para DNP (PostgreSQL) ---
# Nota: usa nacimientos.fecha como fecha_parto. Si madres tiene fecha_parto, adaptar subconsulta.
SQL_DNP_OPTIMIZADO = """
WITH insem_con_partos AS (
    SELECT
        i.id AS inseminacion_id,
        i.madre,
        i.fecha::date AS fecha_inseminacion,
        (
            SELECT n.fecha::date
            FROM nacimientos n
            WHERE n.madre::text = i.madre::text
              AND n.fecha::date < i.fecha::date
            ORDER BY n.fecha DESC
            LIMIT 1
        ) AS fecha_parto_anterior
    FROM inseminaciones i
)
SELECT
    madre,
    fecha_parto_anterior AS fecha_parto,
    fecha_parto_anterior + 21 AS fecha_destete,
    fecha_inseminacion,
    CASE
        WHEN fecha_parto_anterior IS NULL THEN NULL
        WHEN fecha_inseminacion - fecha_parto_anterior - 21 < 0 THEN NULL
        ELSE fecha_inseminacion - fecha_parto_anterior - 21
    END AS dnp
FROM insem_con_partos
ORDER BY madre, fecha_inseminacion;
"""

# Variante si la tabla se llama "inseminacion" (singular)
SQL_DNP_OPTIMIZADO_INSEMINACION = """
WITH insem_con_partos AS (
    SELECT
        i.id AS inseminacion_id,
        i.madre,
        i.fecha::date AS fecha_inseminacion,
        (
            SELECT n.fecha::date
            FROM nacimientos n
            WHERE n.madre::text = i.madre::text
              AND n.fecha::date < i.fecha::date
            ORDER BY n.fecha DESC
            LIMIT 1
        ) AS fecha_parto_anterior
    FROM inseminacion i
)
SELECT
    madre,
    fecha_parto_anterior AS fecha_parto,
    fecha_parto_anterior + 21 AS fecha_destete,
    fecha_inseminacion,
    CASE
        WHEN fecha_parto_anterior IS NULL THEN NULL
        WHEN fecha_inseminacion - fecha_parto_anterior - 21 < 0 THEN NULL
        ELSE fecha_inseminacion - fecha_parto_anterior - 21
    END AS dnp
FROM insem_con_partos
ORDER BY madre, fecha_inseminacion;
"""


def obtener_dnp_sql(conn, tabla_inseminaciones: str = "inseminaciones"):
    """
    Ejecuta la consulta SQL optimizada de DNP.
    conn: conexión psycopg2 o sqlalchemy
    tabla_inseminaciones: 'inseminaciones' o 'inseminacion'
    Devuelve: madre, fecha_parto, fecha_destete, fecha_inseminacion, dnp

    Para resolver el nombre real en runtime: utils.repro_normalization.get_inseminacion_table_name(conn).
    """
    sql = SQL_DNP_OPTIMIZADO if tabla_inseminaciones == "inseminaciones" else SQL_DNP_OPTIMIZADO_INSEMINACION
    try:
        return pd.read_sql_query(sql, conn)
    except Exception as e:
        raise RuntimeError(f"Error al obtener DNP por SQL: {e}") from e
