# -*- coding: utf-8 -*-
"""
Capa de normalización conservadora — datos reproductivos (AgriCerdos).

Objetivo: una sola regla explícita por campo para que métricas nuevas consuman
DataFrames coherentes sin reemplazar la UI ni rutas actuales.

No importar `app` desde aquí (evitar ciclos).

================================================================================
CONTRATO DE DATOS REPRODUCTIVOS — fuente oficial (una regla principal c/u)
================================================================================

1) Fecha de inseminación (evento IA)
   Fuente oficial: columna tipada `fecha_date` (date/datetime) si existe en la fila
   y pasa `fecha_es_analizable`. Si no, columna `fecha` (texto o fecha) parseada
   con `parse_fecha_valor` y filtrada por el mismo criterio de año.

2) Madre (identificador en formularios / BD)
   Fuente oficial: columna `madre` tal como viene en cada tabla.
   Clave de cruce oficial (derivada): `madre_key` = resultado de
   `normalizar_madre_key(madre)` (primer bloque de dígitos; ver doc de función).
   Toda estadística agregada debe unir por `madre_key`, no por igualdad cruda
   texto vs número.

3) Fecha de parto (tabla nacimientos)
   Fuente oficial: si `fecha_destete` (o `fechadestete`) es analizable,
   fecha_parto = fecha_destete - 21 días (convención AgriCerdos).
   Si no hay destete analizable: primer alias válido entre fecha de parto
   explícita: `fecha`, `fecha_parto`, `fecha_nacimiento`, `fecha_nac` parseados.

4) Nacidos vivos
   Fuente oficial: columna `nacidos_vivos` (entero). Nulos o no numéricos → ausente.

5) Destetados
   Fuente oficial: columna `destetados` (entero). Nulos o no numéricos → ausente.

6) Fecha de destete (tabla nacimientos)
   Fuente oficial: `fecha_destete` o `fechadestete` parseada si analizable.
   Solo si falta: fecha_parto_oficial + 21 días (si fecha parto pudo resolverse).

7) Padrillo
   - Contexto inseminación: fuente oficial = columna `padrillo` de la fila IA.
   - Contexto parto: fuente oficial = columna `padrillo` de la fila nacimientos.
   (Pueden discrepar; no unificar en esta capa.)

8) Repetición operativa (declarada en IA)
   Fuente oficial: columna `repitio` normalizada con `normalizar_repitio` →
   'si' | 'no' | None (None = no informado / no interpretable).
   No sustituir por inferencias de cruce IA–parto en esta capa.

Rango de fechas “analizables” para estadísticas (excluye años absurdos p.ej. 1900):
ver `ANALISIS_YEAR_MIN`, `ANALISIS_YEAR_MAX`.
================================================================================
"""
from __future__ import annotations

import re
import unicodedata
import warnings
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Optional

import pandas as pd

# Lactancia estándar (días); no importar desde utils.repro (evita ciclo repro ↔ repro_normalization).
DIAS_LACTANCIA = 21

ANALISIS_YEAR_MIN = 1990
ANALISIS_YEAR_MAX = 2040

# Nombre de tabla: misma prioridad que ver_inseminacion (plural antes que singular)
_TABLAS_IA_CANDIDATAS = ("inseminaciones", "inseminacion")


def normalize_header_name(x: str) -> str:
    """
    Igualdad de encabezados que en la vista de inseminación (sin depender de app).
    Minúsculas, sin acentos, sin espacios/guiones bajos para comparar.
    """
    x = str(x or "").strip().lower()
    x = "".join(
        c for c in unicodedata.normalize("NFKD", x) if not unicodedata.combining(c)
    )
    return x.replace(" ", "").replace("\u00a0", "").replace("_", "")


def _header_map(df: pd.DataFrame) -> dict[str, str]:
    return {normalize_header_name(c): c for c in df.columns}


def _col(hmap: Mapping[str, str], *candidatos: str) -> Optional[str]:
    for cand in candidatos:
        cn = normalize_header_name(cand)
        if cn in hmap:
            return hmap[cn]
    return None


def get_inseminacion_table_name(conn) -> Optional[str]:
    """
    Resuelve el nombre real de la tabla de IA en la BD conectada.

    Regla conservadora (alineada con ver_inseminacion):
      - Si existe `inseminaciones` → se usa esa.
      - Si no, si existe `inseminacion` → singular.
      - Si ninguna → None.

    Para leer todas las filas, usar :func:`read_inseminacion_dataframe` (no asumir
    ``SELECT * FROM inseminacion`` en rutas ni servicios).

    Requiere conexión PostgreSQL (psycopg2).

    Resolución de esquema: prioriza ``current_schema()`` (search_path), luego
    ``public``, coherente con el resto de introspección en este módulo.
    """
    cur = conn.cursor()
    try:
        for t in _TABLAS_IA_CANDIDATAS:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_type = 'BASE TABLE'
                  AND table_schema NOT IN ('pg_catalog', 'information_schema')
                  AND lower(table_name) = lower(%s)
                ORDER BY
                  CASE WHEN table_schema = current_schema() THEN 0
                       WHEN table_schema = 'public' THEN 1
                       ELSE 2 END,
                  table_schema
                LIMIT 1
                """,
                (t,),
            )
            row = cur.fetchone()
            if row:
                try:
                    name = row[0]
                except (TypeError, IndexError, KeyError):
                    name = row.get("table_name") if isinstance(row, dict) else None
                if name:
                    return str(name)
    finally:
        cur.close()
    return None


def read_inseminacion_dataframe(conn) -> pd.DataFrame:
    """
    Lectura de la tabla de inseminación usando **solo** :func:`get_inseminacion_table_name`.

    Es el punto único recomendado para ``SELECT *`` sobre IA (indicadores, reportes,
    repos, etc.). Evita asumir el nombre ``inseminacion`` cuando en la BD existe
    ``inseminaciones``.

    Returns
    -------
    pandas.DataFrame
        Vacío si no hay tabla resoluble o el nombre no es el esperado.
    """
    import logging

    log = logging.getLogger("agricerdos")
    tab = get_inseminacion_table_name(conn)
    if not tab:
        log.warning(
            "inseminación: no hay tabla inseminaciones/inseminacion resoluble; "
            "DataFrame vacío (revisar esquema y search_path)."
        )
        return pd.DataFrame()
    name = str(tab).strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        log.error("inseminación: nombre de tabla inválido %r", tab)
        return pd.DataFrame()
    if name.lower() not in ("inseminacion", "inseminaciones"):
        log.error("inseminación: tabla resuelta no es IA estándar: %r", name)
        return pd.DataFrame()
    return pd.read_sql_query(f'SELECT * FROM "{name}"', conn)


def _resolve_ia_table_schema_pg(conn, table_name: str) -> tuple[Optional[str], Optional[str]]:
    """Devuelve (schema, nombre_tabla) desde information_schema."""
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_type = 'BASE TABLE'
              AND table_schema NOT IN ('pg_catalog', 'information_schema')
              AND lower(table_name) = lower(%s)
            ORDER BY
              CASE WHEN table_schema = current_schema() THEN 0
                   WHEN table_schema = 'public' THEN 1
                   ELSE 2 END,
              table_schema
            LIMIT 1
            """,
            (table_name,),
        )
        r = cur.fetchone()
        if not r:
            return None, None
        try:
            return str(r[0]).strip(), str(r[1]).strip()
        except (TypeError, IndexError, KeyError):
            if isinstance(r, dict):
                return (
                    str(r.get("table_schema") or "").strip() or None,
                    str(r.get("table_name") or "").strip() or None,
                )
            return None, None
    finally:
        cur.close()


def migrate_inseminacion_add_id_column_if_missing(conn) -> None:
    """
    Migración DDL (PostgreSQL): añade columna ``id`` (BIGSERIAL) si no existe.

    Esquemas históricos sin ``id`` rompían enlaces Editar/Eliminar (índice pandas).

    **No invocar desde handlers HTTP ni casos de uso normales.** El esquema debe
    quedar estable vía migraciones o ejecutando ``scripts/migrate_inseminacion_id_column.py``.
    """
    tabla = get_inseminacion_table_name(conn)
    if not tabla:
        return

    cur = conn.cursor()
    try:
        sch, tbl = _resolve_ia_table_schema_pg(conn, tabla)
        if not sch or not tbl:
            return
        cur.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s AND column_name = 'id'
            LIMIT 1
            """,
            (sch, tbl),
        )
        if cur.fetchone():
            return
        fq = f'"{sch}"."{tbl}"'
        cur.execute(
            """
            SELECT EXISTS (
              SELECT 1
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
              JOIN pg_index i ON i.indrelid = c.oid AND i.indisprimary
              WHERE n.nspname = %s AND c.relname = %s
            )
            """,
            (sch, tbl),
        )
        row = cur.fetchone()
        has_pk = bool(row[0]) if row else False
        if not has_pk:
            cur.execute(f"ALTER TABLE {fq} ADD COLUMN id BIGSERIAL PRIMARY KEY")
        else:
            cur.execute(f"ALTER TABLE {fq} ADD COLUMN id BIGSERIAL UNIQUE NOT NULL")
        conn.commit()
    finally:
        cur.close()


def get_inseminacion_pk_column(conn, table_name: str) -> Optional[str]:
    """
    Nombre de la columna identificadora para WHERE/UPDATE (primera de la PK si existe).

    Algunas BD no declaran PRIMARY KEY pero sí SERIAL/nextval, IDENTITY, UNIQUE o un entero.
    """
    def _row1(row):
        if not row:
            return None
        if isinstance(row, dict):
            vals = list(row.values())
            return vals[0] if vals else None
        return row[0]

    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_type = 'BASE TABLE'
              AND table_schema NOT IN ('pg_catalog', 'information_schema')
              AND lower(table_name) = lower(%s)
            ORDER BY
              CASE WHEN table_schema = current_schema() THEN 0
                   WHEN table_schema = 'public' THEN 1
                   ELSE 2 END,
              table_schema
            LIMIT 1
            """,
            (table_name,),
        )
        r0 = cur.fetchone()
        # DictRow (psycopg2 DictCursor) es list-like: [0]=schema, [1]=nombre real en catálogo
        if r0:
            try:
                sch, tbl = r0[0], r0[1]
            except (TypeError, IndexError, KeyError):
                sch = r0.get("table_schema") if isinstance(r0, dict) else None
                tbl = r0.get("table_name") if isinstance(r0, dict) else None
        else:
            cur.execute("SELECT current_schema()")
            rcs = cur.fetchone()
            sch = (
                str(rcs[0]).strip()
                if rcs and rcs[0] is not None
                else "public"
            )
            tbl = table_name
        if not sch or not tbl:
            return None
        sch = str(sch).strip()
        tbl = str(tbl).strip()

        # 1) pg_catalog: PK por oid (evita fallos de %s::regclass con nombres citados / mayúsculas)
        cur.execute(
            """
            SELECT a.attname::text
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_index i ON i.indrelid = c.oid AND i.indisprimary
            JOIN pg_attribute a
              ON a.attrelid = c.oid AND a.attnum = ANY(i.indkey) AND NOT a.attisdropped
            WHERE n.nspname = %s AND c.relname = %s
            ORDER BY a.attnum
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        # 1b) pg_attribute: columnas enteras por catálogo físico (vistas sin PK, dominios raros, etc.)
        cur.execute(
            """
            SELECT a.attname::text
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            JOIN pg_type t ON t.oid = a.atttypid
            WHERE n.nspname = %s AND c.relname = %s
              AND t.typname IN ('int2', 'int4', 'int8')
              AND lower(a.attname) IN ('id', 'inseminacion_id', 'id_inseminacion', 'idinseminacion')
            ORDER BY a.attnum
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        cur.execute(
            """
            SELECT a.attname::text
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            JOIN pg_type t ON t.oid = a.atttypid
            WHERE n.nspname = %s AND c.relname = %s
              AND t.typname IN ('int2', 'int4', 'int8')
              AND a.attname ILIKE %s
            ORDER BY a.attnum
            LIMIT 1
            """,
            (sch, tbl, "%id%"),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        cur.execute(
            """
            SELECT kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            WHERE tc.table_schema = %s
              AND tc.table_name = %s
              AND tc.constraint_type = 'PRIMARY KEY'
            ORDER BY kcu.ordinal_position
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        # Nombre exacto o variante común (incl. mayúsculas en columnas citadas)
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
              AND lower(column_name) IN (
                  'id', 'inseminacion_id', 'id_inseminacion', 'idinseminacion',
                  'codigo', 'cod', 'nid', 'idx'
              )
            ORDER BY ordinal_position
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        for cand in (
            "id",
            "inseminacion_id",
            "id_inseminacion",
            "idinseminacion",
            "codigo",
            "cod",
            "nid",
            "idx",
        ):
            cur.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s AND column_name = %s
                """,
                (sch, tbl, cand),
            )
            if cur.fetchone():
                return cand

        # SERIAL / secuencia (importaciones sin PK declarada; default nextval(...))
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
              AND column_default IS NOT NULL
              AND column_default LIKE %s
            ORDER BY ordinal_position
            LIMIT 1
            """,
            (sch, tbl, "%nextval%"),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)
        # IDENTITY (PostgreSQL 10+)
        try:
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                  AND is_identity = 'YES'
                ORDER BY ordinal_position
                LIMIT 1
                """,
                (sch, tbl),
            )
            v = _row1(cur.fetchone())
            if v:
                return str(v)
        except Exception:
            pass

        # UNIQUE de una sola columna (primer ítem)
        cur.execute(
            """
            SELECT kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            WHERE tc.table_schema = %s
              AND tc.table_name = %s
              AND tc.constraint_type = 'UNIQUE'
            ORDER BY tc.constraint_name, kcu.ordinal_position
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        # Entero con "id" en el nombre
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
              AND data_type IN ('smallint', 'integer', 'bigint')
              AND column_name ILIKE %s
            ORDER BY ordinal_position
            LIMIT 1
            """,
            (sch, tbl, "%id%"),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        # Último recurso: primera columna entera que no sea un dato de negocio obvio
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
              AND data_type IN ('smallint', 'integer', 'bigint')
              AND lower(column_name) NOT IN ('madre', 'padrillo', 'cantidad', 'numero')
            ORDER BY ordinal_position
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)

        # Último recurso catálogo: primera columna int2/int4/int8 por orden físico (muchas tablas: id primero)
        cur.execute(
            """
            SELECT a.attname::text
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            JOIN pg_type t ON t.oid = a.atttypid
            WHERE n.nspname = %s AND c.relname = %s
              AND t.typname IN ('int2', 'int4', 'int8')
            ORDER BY a.attnum
            LIMIT 1
            """,
            (sch, tbl),
        )
        v = _row1(cur.fetchone())
        if v:
            return str(v)
    finally:
        cur.close()
    return None


def sql_select_inseminacion(conn, columns: str = "*") -> tuple[Optional[str], str]:
    """
    Devuelve (nombre_tabla_o_None, SQL listo para read_sql).
    columns: lista de columnas o "*" (no confiar en input externo sin whitelist).
    """
    tabla = get_inseminacion_table_name(conn)
    if not tabla:
        return None, ""
    # columns validado: solo si viene de llamadas internas con literales
    return tabla, f"SELECT {columns} FROM {tabla}"


def read_sql_query_compat(sql: str, conn) -> pd.DataFrame:
    """
    pd.read_sql_query con psycopg2: pandas emite UserWarning poco útil; se silencia acotadamente.
    Reutilizable desde rutas que lean SQL con la misma conexión.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=".*only supports SQLAlchemy connectable.*",
            category=UserWarning,
        )
        return pd.read_sql_query(sql, conn)


def load_inseminacion_dataframe(conn, columns: str = "*") -> pd.DataFrame:
    """
    Carga la tabla de IA unificada (cualquier nombre real).
    Si no hay tabla IA, DataFrame vacío.
    """
    tabla, sql = sql_select_inseminacion(conn, columns)
    if not tabla:
        return pd.DataFrame()
    return read_sql_query_compat(sql, conn)


def load_nacimientos_dataframe(conn, columns: str = "*") -> pd.DataFrame:
    """
    Carga la tabla nacimientos (métricas deben usar luego enrich_nacimientos_dataframe).
    """
    return read_sql_query_compat(f"SELECT {columns} FROM nacimientos", conn)


def normalizar_madre_key(value: Any) -> Optional[str]:
    """
    Clave única de cruce entre `inseminacion*` y `nacimientos`.

    Regla única:
      - Tomar el **primer grupo de dígitos** del string/numérico (regex \\d+).
      - Normalizar a string decimal sin perder el número: `str(int(grupo))`.
      - Si no hay dígitos → None (fila no usable para cruce por madre).

    Ejemplos: "  042 ", 42.0, "Hembra 99" → "42" / "99".
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip()
    if not s:
        return None
    m = re.search(r"(\d+)", s)
    if not m:
        return None
    try:
        return str(int(m.group(1)))
    except ValueError:
        return None


def _to_date(v: Any) -> Optional[date]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, datetime):
        return v.date()
    ts = pd.to_datetime(v, errors="coerce", dayfirst=False)
    if pd.isna(ts):
        return None
    try:
        return ts.date()
    except Exception:
        return None


def fecha_es_analizable(d: Optional[date]) -> bool:
    """True si la fecha es no nula y el año está en rango analizable (excluye 1900, etc.)."""
    if d is None:
        return False
    y = d.year
    return ANALISIS_YEAR_MIN <= y <= ANALISIS_YEAR_MAX


def parse_fecha_valor(value: Any) -> Optional[date]:
    """
    Parsea un valor escalar a date sin aplicar aún el filtro de año analizable.
    """
    return _to_date(value)


def fecha_inseminacion_oficial(row: pd.Series, hmap: Optional[dict[str, str]] = None) -> Optional[date]:
    """
    Contrato: prioridad fecha tipada `fecha_date` → luego `fecha`.
    Solo devuelve fecha si `fecha_es_analizable`.
    """
    h = hmap if hmap is not None else _header_map(row.to_frame().T)
    c_date = _col(h, "fecha_date")
    c_fecha = _col(h, "fecha")
    d: Optional[date] = None
    if c_date and c_date in row.index:
        d = parse_fecha_valor(row[c_date])
        if fecha_es_analizable(d):
            return d
    if c_fecha and c_fecha in row.index:
        d = parse_fecha_valor(row[c_fecha])
        if fecha_es_analizable(d):
            return d
    return None


def fecha_destete_cruda(row: pd.Series, hmap: Optional[dict[str, str]] = None) -> Optional[date]:
    """fecha_destete / fechadestete parseada (sin inferencia desde parto)."""
    h = hmap if hmap is not None else _header_map(row.to_frame().T)
    for alias in ("fecha_destete", "fechadestete"):
        c = _col(h, alias)
        if c and c in row.index:
            d = parse_fecha_valor(row[c])
            if fecha_es_analizable(d):
                return d
    return None


def fecha_parto_oficial_nac(row: pd.Series, hmap: Optional[dict[str, str]] = None) -> Optional[date]:
    """
    Contrato nacimientos:
      1) Si hay destete analizable → parto = destete - 21.
      2) Si no, primer alias analizable: fecha, fecha_parto, fecha_nacimiento, fecha_nac.
    """
    h = hmap if hmap is not None else _header_map(row.to_frame().T)
    fd = fecha_destete_cruda(row, h)
    if fd:
        return fd - timedelta(days=DIAS_LACTANCIA)
    for alias in ("fecha", "fecha_parto", "fecha_nacimiento", "fecha_nac"):
        c = _col(h, alias)
        if c and c in row.index:
            d = parse_fecha_valor(row[c])
            if fecha_es_analizable(d):
                return d
    return None


def fecha_destete_oficial_nac(row: pd.Series, hmap: Optional[dict[str, str]] = None) -> Optional[date]:
    """
    Contrato: destete explícito analizable; si falta, parto oficial + 21 si hay parto.
    """
    h = hmap if hmap is not None else _header_map(row.to_frame().T)
    fd = fecha_destete_cruda(row, h)
    if fd:
        return fd
    fp = fecha_parto_oficial_nac(row, h)
    if fp:
        return fp + timedelta(days=DIAS_LACTANCIA)
    return None


def normalizar_repitio(value: Any) -> Optional[str]:
    """
    Repetición declarativa IA → 'si' | 'no' | None.
    None = vacío / no interpretable.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    s = "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
    )
    if s in ("si", "sí", "s", "1", "true", "yes", "y"):
        return "si"
    if s in ("no", "n", "0", "false"):
        return "no"
    return None


def entero_seguro(value: Any) -> Optional[int]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        if isinstance(value, str) and not str(value).strip():
            return None
        return int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def padrillo_ia(row: pd.Series, hmap: Optional[dict[str, str]] = None) -> Optional[str]:
    h = hmap if hmap is not None else _header_map(row.to_frame().T)
    c = _col(h, "padrillo")
    if not c or c not in row.index:
        return None
    v = row[c]
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return s if s else None


def enrich_inseminacion_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Añade columnas canónicas para consumo de métricas (no modifica columnas originales).
      - madre_key, fecha_ia_oficial, ia_analizable, repitio_norm, padrillo_norm
    """
    if df.empty:
        return df
    out = df.copy()
    h = _header_map(out)

    def madre_key_s(row):
        c = _col(h, "madre")
        return normalizar_madre_key(row[c]) if c else None

    out["madre_key"] = out.apply(madre_key_s, axis=1)

    def f_ia(row):
        return fecha_inseminacion_oficial(row, h)

    out["fecha_ia_oficial"] = out.apply(f_ia, axis=1)
    out["ia_analizable"] = out["fecha_ia_oficial"].apply(
        lambda x: x is not None and fecha_es_analizable(x)
    )

    def rp(row):
        c = _col(h, "repitio")
        return normalizar_repitio(row[c]) if c else None

    out["repitio_norm"] = out.apply(rp, axis=1)
    out["padrillo_norm"] = out.apply(lambda row: padrillo_ia(row, h), axis=1)
    return out


def enrich_nacimientos_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Añade: madre_key, fecha_parto_oficial, fecha_destete_oficial, nacidos_vivos_int,
    destetados_int, padrillo_norm.
    """
    if df.empty:
        return df
    out = df.copy()
    h = _header_map(out)

    def mk(row):
        c = _col(h, "madre")
        return normalizar_madre_key(row[c]) if c else None

    out["madre_key"] = out.apply(mk, axis=1)

    out["fecha_parto_oficial"] = out.apply(lambda row: fecha_parto_oficial_nac(row, h), axis=1)
    out["fecha_destete_oficial"] = out.apply(lambda row: fecha_destete_oficial_nac(row, h), axis=1)

    def nv(row):
        c = _col(h, "nacidos_vivos")
        return entero_seguro(row[c]) if c else None

    def dt(row):
        c = _col(h, "destetados")
        return entero_seguro(row[c]) if c else None

    out["nacidos_vivos_int"] = out.apply(nv, axis=1)
    out["destetados_int"] = out.apply(dt, axis=1)
    out["padrillo_norm"] = out.apply(lambda row: padrillo_ia(row, h), axis=1)
    return out
