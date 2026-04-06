"""
Insumos y tabla ``precios``: slugs canónicos, sincronización con formulación, IVA.

Usado por ``routes.alimentacion`` y ``routes.nutricion`` para evitar imports cruzados entre blueprints.

================================================================================
Contrato de dominio — ``precios`` y fila Precio en ``formula_rows``
================================================================================

**Fuente de verdad operativa para precio base por insumo (slug canónico)** es la tabla
PostgreSQL ``precios`` (columna de precio según ``_precios_columna_precio``, más
``iva_105`` / ``iva_21`` donde existan). La UI de formulación muestra precios finales
con IVA leyendo desde ``precios``; no uses ``SELECT * FROM precios`` suelto en rutas:
usá :func:`fetch_precios_dataframe`.

La fila de etapa que empieza por "Precio" en ``formula_rows`` (JSONB) **no se elimina**:
guarda valores en celdas alineados a la matriz (incl. núcleos). Es una **vista
persistida** de la grilla; puede contener precio base o valores editados antes de sync.
Si difiere de ``precios``, mandan los valores de ``precios`` para costos que leen la
tabla en el momento del cálculo, salvo donde el código copia explícitamente en un
sentido u otro (ver sync abajo).

**API pública de sync (usar solo estas desde rutas/servicios)**:

1. ``ensure_canonical_precios_rows(conn, normalizar_fn)`` — asegura filas canónicas en
   ``precios`` (migración legacy si aplica + INSERT de slugs faltantes). GET de
   formulación / editar precios / costo capón.
2. ``sync_precios_table_to_formula_price_row(conn, normalizar_fn)`` — **precios → fila
   Precio** (único camino tras escribir ``precios`` y querer reflejar en ``formula_rows``).
3. ``upsert_canonical_base_price(...)`` — **fila Precio / formulación → ``precios``**
   (precio *base* ya convertido; UPSERT parcial por slug). Usado desde
   ``guardar_formulacion`` y ``guardar_nucleos_puros``. La pantalla "Editar precios"
   sigue usando ``repositories.alimentacion_repository.upsert_precio_insumo_completo``
   (etiqueta + IVA + precio) y **debe** llamar luego a (2).

4. Flujo guardado grilla completo: ``replace_from_wide_dataframe`` + bucles que llaman a
   ``upsert_canonical_base_price`` (``routes.guardar_formulacion``). No llamar a (2) al
   final salvo necesidad de re-alinear redondeos (hoy no, para no tocar números).

5. **Legacy** ``/guardar-formulas``: solo ``replace_from_wide``; **no** toca ``precios``
   ni sync oficial — queda desalineación posible (ver warning en la ruta).

Implementación interna: ``_sincronizar_insumos_precios_desde_formulas``,
``_aplicar_precios_tabla_a_fila_formulas`` (no llamar directo fuera de este módulo).

**Snapshots** (p. ej. ``costos_alimentacion``): filas grabadas al registrar una
elaboración; **no** se recalculan si después cambia ``precios``. Eso es intencional
(congelación contable); ver repositorio de alimentación.
================================================================================
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd
from psycopg2 import sql

from repositories import formulas_matrix as _fmx
from repositories.formulas_legacy import fetch_legacy_formulas_wide_if_allowed

logger = logging.getLogger("agricerdos")


def fetch_precios_dataframe(conn) -> pd.DataFrame:
    """
    Lectura centralizada de la tabla ``precios`` (SELECT *).

    Todas las rutas y servicios que necesiten el catálogo de precios deben usar esta
    función para mantener un solo punto de lectura y validaciones suaves.

    Returns
    -------
    DataFrame
        Columnas con ``str.strip()`` aplicado a los nombres. Puede estar vacío.
    """
    df = pd.read_sql_query("SELECT * FROM precios", conn)
    df.columns = [str(c).strip() for c in df.columns]
    dcols = {str(c).strip().lower(): c for c in df.columns}
    if df.empty:
        logger.warning(
            "precios: tabla vacía; formulación, elaboraciones y costo capón pueden ver ceros."
        )
    elif not any(
        k in dcols for k in ("insumo", "ingrediente", "nombre", "producto")
    ):
        logger.warning(
            "precios: no hay columna insumo/ingrediente/nombre/producto reconocible; "
            "revisar esquema o search_path."
        )
    return df


def _resolve_precios_insumo_y_precio_columns(dfp: pd.DataFrame, conn) -> tuple[Optional[str], Optional[str]]:
    """Columnas reales de texto de insumo y de precio (misma heurística que lecturas masivas)."""
    if dfp.empty:
        return None, None
    dcols = {str(c).strip().lower(): c for c in dfp.columns}
    col_ins = (
        dcols.get("insumo")
        or dcols.get("ingrediente")
        or dcols.get("nombre")
        or dcols.get("producto")
    )
    col_precio_n = _precios_columna_precio(conn)
    col_p = dcols.get(str(col_precio_n).strip().lower())
    if not col_p:
        for c in dfp.columns:
            lc = str(c).strip().lower()
            if col_ins and lc == str(col_ins).strip().lower():
                continue
            if "precio" in lc:
                col_p = c
                break
    return col_ins, col_p


def lookup_precio_by_insumo_text_ci(
    conn,
    insumo_buscar: str,
    *,
    dfp: Optional[pd.DataFrame] = None,
) -> Optional[float]:
    """
    Primera fila de ``precios`` cuyo texto de insumo coincide con ``insumo_buscar``
    (comparación ``LOWER(TRIM(...))`` en Python).

    Usa :func:`fetch_precios_dataframe` si no se pasa ``dfp``; **no** ejecutar
    ``SELECT`` ad-hoc sobre ``precios`` desde rutas.
    """
    if not (insumo_buscar or "").strip():
        return None
    if dfp is None:
        dfp = fetch_precios_dataframe(conn)
    col_ins, col_p = _resolve_precios_insumo_y_precio_columns(dfp, conn)
    if not col_ins or not col_p:
        return None
    target = str(insumo_buscar).lower().strip()
    for _, row in dfp.iterrows():
        cell = row[col_ins]
        raw = str(cell).strip().lower() if cell is not None else ""
        if raw != target:
            continue
        try:
            pv = row[col_p]
            if pv is None or str(pv).strip() in ("", "nan"):
                return None
            return float(str(pv).replace(",", "."))
        except (TypeError, ValueError):
            return None
    return None


FORMULAS_DEFAULT_DATA = [
    {'etapa': 'Precio ($/kg)', 'nucleo_fase_3_iniciador': 2000, 'nucleo_fase_4_recria': 3160, 'nucleo_desarrollo': 5,
     'nucleo_gestacion': 2053, 'nucleo_lactancia': 2127, 'nucleo_terminacion': 5, 'expeller_soja': 350, 'maiz': 210,
     'alfalfa': 150, 'cobre': 100, 'aceite_soja': 100, 'secuestrante': 2000, 'otro': 0, 'costo_x_tonelada': 0},
    {'etapa': 'fase 3 - iniciador', 'nucleo_fase_3_iniciador': 150, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 0,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 0, 'nucleo_terminacion': 0, 'expeller_soja': 370, 'maiz': 480,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 530300},
    {'etapa': 'fase 4 - recria', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 100, 'nucleo_desarrollo': 0,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 0, 'nucleo_terminacion': 0, 'expeller_soja': 385, 'maiz': 513,
     'alfalfa': 0, 'cobre': 2, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 558680},
    {'etapa': 'desarrollo', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 40,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 0, 'nucleo_terminacion': 0, 'expeller_soja': 360, 'maiz': 600,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 252200},
    {'etapa': 'desarrollo 2', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 40,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 0, 'nucleo_terminacion': 0, 'expeller_soja': 360, 'maiz': 600,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 252200},
    {'etapa': 'gestacion', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 0,
     'nucleo_gestacion': 40, 'nucleo_lactancia': 0, 'nucleo_terminacion': 0, 'expeller_soja': 230, 'maiz': 730,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 315920},
    {'etapa': 'lactancia', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 0,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 40, 'nucleo_terminacion': 0, 'expeller_soja': 380, 'maiz': 580,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 339880},
    {'etapa': 'terminacion', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 0,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 0, 'nucleo_terminacion': 40, 'expeller_soja': 290, 'maiz': 670,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 242400},
    {'etapa': 'otro', 'nucleo_fase_3_iniciador': 0, 'nucleo_fase_4_recria': 0, 'nucleo_desarrollo': 0,
     'nucleo_gestacion': 0, 'nucleo_lactancia': 0, 'nucleo_terminacion': 0, 'expeller_soja': 0, 'maiz': 0,
     'alfalfa': 0, 'cobre': 0, 'aceite_soja': 0, 'secuestrante': 0, 'otro': 0, 'costo_x_tonelada': 0},
]
def _reparar_esquema_tabla_precios(conn):
    """
    Solo DML: copia valores legacy hacia ``insumo`` cuando existan columnas alternativas.
    RENAME/ADD de columnas: fuera del runtime (``scripts/apply_baseline_schema.py``).
    """
    cur = conn.cursor()
    cur.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_name = 'precios' AND table_schema = ANY (current_schemas(true))
        ORDER BY ordinal_position
        """
    )
    cols = [r[0] for r in cur.fetchall()]
    if not cols:
        return

    def _lm():
        return {str(c).lower(): c for c in cols}

    lm = _lm()
    if "insumo" not in lm:
        return

    insumo_col = lm["insumo"]
    for alt in ("ingrediente", "nombre", "producto", "item"):
        if alt not in lm:
            continue
        other = lm[alt]
        if str(other).lower() == "insumo":
            continue
        cur.execute(
            sql.SQL(
                "UPDATE precios SET {ins} = LOWER(TRIM(COALESCE({oth}::text, ''))) "
                "WHERE {ins} IS NULL OR TRIM(COALESCE({ins}::text, '')) = ''"
            ).format(ins=sql.Identifier(insumo_col), oth=sql.Identifier(other))
        )
        conn.commit()

    _precios_columna_precio(conn)


def _precios_columna_precio(conn):
    """Nombre real de la columna de precio; sin DDL. Requiere esquema alineado (baseline)."""
    cur = conn.cursor()
    cur.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_name = 'precios' AND table_schema = ANY (current_schemas(true))
        """
    )
    cols = [str(r[0]).strip() for r in cur.fetchall()]
    cols_lower = [c.lower() for c in cols]
    for cand in ["precio ($/kg)", "precio_kg", "precio_por_kg", "precio"]:
        if cand in cols:
            return cand
        idx = cols_lower.index(cand.lower()) if cand.lower() in cols_lower else -1
        if idx >= 0:
            return cols[idx]
    for c in cols:
        if c.lower() != "insumo" and "precio" in c.lower():
            return c
    return "precio_kg"

# --- Insumos de precio: una fila canónica por concepto (sin duplicados por guiones/espacios) ---
PRECIOS_INSUMOS_CANONICOS_ORDEN = [
    "fase_1_nursery",
    "fase_2_transicion",
    "fase_3_inicial",
    "fase_4_recria",
    "desarrollo",
    "terminacion",
    "gestacion",
    "lactancia",
    "maiz",
    "expeller_soja",
    "aceite",
    "cobre",
    "secuestrante",
    "0",
    "00",
]

PRECIOS_INSUMOS_ETIQUETA_DEFAULT = {
    "fase_1_nursery": "Fase 1 Nursery",
    "fase_2_transicion": "Fase 2 Transicion",
    "fase_3_inicial": "Fase 3 Inicial",
    "fase_4_recria": "Fase 4 recria",
    "desarrollo": "Desarrollo",
    "terminacion": "Terminacion",
    "gestacion": "Gestacion",
    "lactancia": "Lactancia",
    "maiz": "Maiz",
    "expeller_soja": "Expeller de Soja",
    "aceite": "Aceite",
    "cobre": "Cobre",
    "secuestrante": "Secuestrante",
    "0": "0",
    "00": "00",
}

_PRECIOS_INSUMOS_CANONICAL_SET = frozenset(PRECIOS_INSUMOS_CANONICOS_ORDEN)

_DEFAULT_PRECIOS_POR_SLUG = {
    "fase_1_nursery": 4000.0,
    "fase_2_transicion": 4500.0,
    "fase_3_inicial": 3961.0,
    "fase_4_recria": 3690.0,
    "desarrollo": 1405.0,
    "terminacion": 1047.0,
    "gestacion": 1429.0,
    "lactancia": 2102.0,
    "maiz": 255.0,
    "expeller_soja": 430.0,
    "aceite": 100.0,
    "cobre": 100.0,
    "secuestrante": 2000.0,
    "0": 0.0,
    "00": 0.0,
}

# Clave normalizada (como `normalizar()`) -> slug canónico almacenado en `precios.insumo`
PRECIOS_INSUMO_ALIASES = {
    "nursery": "fase_1_nursery",
    "fase 1 nursery": "fase_1_nursery",
    "fase_1_nursery": "fase_1_nursery",
    "transicion": "fase_2_transicion",
    "fase 2 transicion": "fase_2_transicion",
    "fase_2_transicion": "fase_2_transicion",
    "nucleo_fase_3_iniciador": "fase_3_inicial",
    "nucleo fase 3 iniciador": "fase_3_inicial",
    "fase 3 iniciador": "fase_3_inicial",
    "fase 3 - iniciador": "fase_3_inicial",
    "inicial": "fase_3_inicial",
    "nucleo_fase_4_recria": "fase_4_recria",
    "nucleo fase 4 recria": "fase_4_recria",
    "fase 4 recria": "fase_4_recria",
    "fase 4 - recria": "fase_4_recria",
    "nucleo_desarrollo": "desarrollo",
    "nucleo desarrollo": "desarrollo",
    "nucleo": "desarrollo",
    "nucleo_terminacion": "terminacion",
    "nucleo terminacion": "terminacion",
    "nucleo_gestacion": "gestacion",
    "nucleo gestacion": "gestacion",
    "nucleo_lactancia": "lactancia",
    "nucleo lactancia": "lactancia",
    "expeller_soja": "expeller_soja",
    "expeller de soja": "expeller_soja",
    "expeller soja": "expeller_soja",
    "aceite_soja": "aceite",
    "aceite de soja": "aceite",
    "nucleo_0": "0",
    "nucleo 0": "0",
    "nucleo fase 0": "0",
    "nucleo doble 0": "0",
    "nucleo_00": "00",
    "nucleo 00": "00",
    "nucleo doble 00": "00",
}

NUCLEOS_PUROS_SLUG_MAP = {
    "nursery": "fase_1_nursery",
    "transicion": "fase_2_transicion",
    "0": "0",
    "00": "00",
}
def _slug_insumo_precio_desde_texto(texto, normalizar_fn):
    """Devuelve el slug canónico si el texto es un insumo de precio conocido; si no, None."""
    n = normalizar_fn(str(texto).strip()) if texto is not None else ""
    if not n:
        return None
    if n in _PRECIOS_INSUMOS_CANONICAL_SET:
        return n
    return PRECIOS_INSUMO_ALIASES.get(n)


def _insumo_precio_key(col_name, normalizar_fn):
    """Clave de precio para una columna de `formulas` (slug canónico o nombre suelto p. ej. alfalfa)."""
    n = normalizar_fn(str(col_name))
    if not n:
        return n
    slug = _slug_insumo_precio_desde_texto(str(col_name), normalizar_fn)
    return slug if slug is not None else n


def _asegurar_columna_etiqueta_precios(conn):
    """Sin DDL en runtime."""
    pass


def _asegurar_columnas_iva_precios(conn):
    """Sin DDL en runtime."""
    pass


def _precio_con_iva_insumo(precio_base, iva_105, iva_21):
    """Precio final según flags guardados (21% gana si ambos vinieran True)."""
    try:
        p = float(precio_base)
    except (TypeError, ValueError):
        p = 0.0
    if iva_21:
        return round(p * 1.21, 4)
    if iva_105:
        return round(p * 1.105, 4)
    return round(p, 4)


def _precio_base_desde_final_para_guardar(precio_final, iva_105, iva_21):
    """
    Invierte el cálculo de IVA para persistir en `precios.precio` (siempre base)
    cuando el usuario editó el valor mostrado con IVA incluido.
    """
    try:
        x = float(precio_final)
    except (TypeError, ValueError):
        return 0.0
    if iva_21:
        return round(x / 1.21, 6)
    if iva_105:
        return round(x / 1.105, 6)
    return round(x, 6)


def _precios_iva_map_desde_conn(conn):
    """insumo (slug) -> (iva_105, iva_21) desde tabla precios."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT insumo, iva_105, iva_21 FROM precios")
        rows = cur.fetchall()
    except Exception:
        return {}
    out = {}
    for r in rows:
        if not r or r[0] is None:
            continue
        slug = str(r[0]).strip()
        try:
            i105 = bool(r[1]) if len(r) > 1 and r[1] is not None else False
            i21 = bool(r[2]) if len(r) > 2 and r[2] is not None else False
        except (TypeError, ValueError, IndexError):
            i105, i21 = False, False
        if i105 and i21:
            i105 = False
        out[slug] = (i105, i21)
    return out


def _df_precios_a_slug_precios_finales(dfp, col_ins, col_precio, normalizar_fn):
    """
    Igual que _df_precios_a_slug_precios pero cada valor es precio final ($/kg)
    según iva_105 / iva_21 en la fila de `precios`.
    """
    has_105 = "iva_105" in dfp.columns
    has_21 = "iva_21" in dfp.columns
    slug_precios = {}
    for _, row in dfp.iterrows():
        raw = str(row[col_ins]).strip()
        if not raw or raw.lower() == "nan":
            continue
        slug = _slug_insumo_precio_desde_texto(raw, normalizar_fn)
        if slug is None:
            slug = raw if raw in _PRECIOS_INSUMOS_CANONICAL_SET else None
        if slug is None:
            continue
        try:
            pv = row[col_precio]
            p = (
                float(str(pv).replace(",", "."))
                if pv is not None and str(pv).strip() not in ("", "nan")
                else 0.0
            )
        except (TypeError, ValueError):
            p = 0.0
        iv105 = False
        iv21 = False
        if has_105:
            try:
                v = row["iva_105"]
                iv105 = bool(v) if pd.notna(v) else False
            except (KeyError, TypeError, ValueError):
                iv105 = False
        if has_21:
            try:
                v = row["iva_21"]
                iv21 = bool(v) if pd.notna(v) else False
            except (KeyError, TypeError, ValueError):
                iv21 = False
        if iv105 and iv21:
            iv105 = False
        p_fin = _precio_con_iva_insumo(p, iv105, iv21)
        prev = slug_precios.get(slug)
        if prev is None or (p_fin != 0 and prev == 0):
            slug_precios[slug] = p_fin
        elif p_fin != 0:
            slug_precios[slug] = max(prev, p_fin)
    for s in PRECIOS_INSUMOS_CANONICOS_ORDEN:
        base_def = float(_DEFAULT_PRECIOS_POR_SLUG.get(s, 0.0))
        slug_precios.setdefault(s, _precio_con_iva_insumo(base_def, False, False))
    return slug_precios


def _expandir_precios_slug_a_claves(slug_precios, normalizar_fn):
    """Mapa normalizado -> precio para columnas de formulas y compatibilidad (nursery, nucleo_terminacion, etc.)."""
    out = {}
    for slug, p in slug_precios.items():
        try:
            pf = float(p)
        except (TypeError, ValueError):
            pf = 0.0
        out[normalizar_fn(slug)] = pf
    for alias_n, slug in PRECIOS_INSUMO_ALIASES.items():
        if slug in slug_precios:
            try:
                out[alias_n] = float(slug_precios[slug])
            except (TypeError, ValueError):
                out[alias_n] = 0.0
    return out


def _df_precios_a_slug_precios(dfp, col_ins, col_precio, normalizar_fn):
    slug_precios = {}
    for _, row in dfp.iterrows():
        raw = str(row[col_ins]).strip()
        if not raw or raw.lower() == "nan":
            continue
        slug = _slug_insumo_precio_desde_texto(raw, normalizar_fn)
        if slug is None:
            slug = raw if raw in _PRECIOS_INSUMOS_CANONICAL_SET else None
        if slug is None:
            continue
        try:
            pv = row[col_precio]
            p = float(str(pv).replace(",", ".")) if pv is not None and str(pv).strip() not in ("", "nan") else 0.0
        except (TypeError, ValueError):
            p = 0.0
        prev = slug_precios.get(slug)
        if prev is None or (p != 0 and prev == 0):
            slug_precios[slug] = p
        elif p != 0:
            slug_precios[slug] = max(prev, p)
    for s in PRECIOS_INSUMOS_CANONICOS_ORDEN:
        slug_precios.setdefault(s, _DEFAULT_PRECIOS_POR_SLUG.get(s, 0.0))
    return slug_precios


def _precios_tabla_necesita_migracion_canonica(conn):
    cur = conn.cursor()
    cur.execute("SELECT insumo FROM precios")
    rows = [str(r[0]).strip() for r in cur.fetchall() if r[0] is not None]
    if len(rows) != len(_PRECIOS_INSUMOS_CANONICAL_SET):
        return True
    seen = set()
    for ins in rows:
        if ins not in _PRECIOS_INSUMOS_CANONICAL_SET:
            return True
        seen.add(ins)
    return len(seen) != len(_PRECIOS_INSUMOS_CANONICAL_SET)


def _migrar_tabla_precios_a_canonicos(conn, normalizar_fn):
    """Una sola vez: fusiona filas legacy en los 15 slugs y reescribe `precios`."""
    import pandas as pd

    _asegurar_columna_etiqueta_precios(conn)
    cur = conn.cursor()
    df = fetch_precios_dataframe(conn)
    dcols = {str(c).strip().lower(): c for c in df.columns}
    col_ins = (
        dcols.get("insumo")
        or dcols.get("ingrediente")
        or dcols.get("nombre")
        or dcols.get("producto")
    )
    col_precio_n = _precios_columna_precio(conn)
    col_p = dcols.get(str(col_precio_n).strip().lower())
    if not col_p:
        for c in df.columns:
            lc = str(c).strip().lower()
            if lc != str(col_ins).strip().lower() and "precio" in lc:
                col_p = c
                break
    col_et = dcols.get("etiqueta")

    merged = {s: 0.0 for s in PRECIOS_INSUMOS_CANONICOS_ORDEN}
    etiquetas = {}

    if col_ins and col_p and not df.empty:
        for _, row in df.iterrows():
            raw = str(row[col_ins]).strip()
            slug = _slug_insumo_precio_desde_texto(raw, normalizar_fn)
            if slug is None and raw in _PRECIOS_INSUMOS_CANONICAL_SET:
                slug = raw
            if slug not in _PRECIOS_INSUMOS_CANONICAL_SET:
                continue
            try:
                p = float(str(row[col_p]).replace(",", "."))
            except (TypeError, ValueError):
                p = 0.0
            if p != 0:
                merged[slug] = max(merged[slug], p)
            elif merged[slug] == 0:
                merged[slug] = p
            if col_et and col_et in row.index and pd.notna(row[col_et]):
                et = str(row[col_et]).strip()
                if et and et.lower() not in ("nan", "none"):
                    etiquetas[slug] = et

    # Fila Precio: formula_rows; tabla ``formulas`` solo si flag explícito (ver formulas_legacy)
    df_f = pd.DataFrame()
    if _fmx.table_formula_rows_exists(conn):
        df_f, _ = _fmx.wide_dataframe_from_storage(
            conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
        )
    else:
        leg = fetch_legacy_formulas_wide_if_allowed(conn)
        if leg is not None:
            df_f = leg
    if not df_f.empty:
        col_etapa = next((c for c in df_f.columns if normalizar_fn(c) == "etapa"), None)
        if col_etapa:
            mask_p = df_f[col_etapa].astype(str).str.lower().str.strip().str.startswith("precio")
            if mask_p.any():
                fila_p = df_f[mask_p].iloc[0]
                for col in df_f.columns:
                    if normalizar_fn(col) == "etapa" or _es_columna_costo_formula(col):
                        continue
                    slug = _insumo_precio_key(col, normalizar_fn)
                    if slug not in _PRECIOS_INSUMOS_CANONICAL_SET:
                        continue
                    try:
                        raw_v = fila_p[col]
                        v = float(str(raw_v).replace(",", ".")) if raw_v is not None and str(raw_v).strip() not in ("", "nan", "None") else 0.0
                    except (TypeError, ValueError):
                        v = 0.0
                    if v != 0:
                        merged[slug] = max(merged[slug], v)

    col_q = (
        f'"{col_precio_n}"'
        if " " in col_precio_n or "(" in col_precio_n
        else col_precio_n
    )
    cur.execute("DELETE FROM precios")
    for slug in PRECIOS_INSUMOS_CANONICOS_ORDEN:
        pr = float(merged.get(slug, 0.0) or 0.0)
        if pr == 0.0:
            pr = float(_DEFAULT_PRECIOS_POR_SLUG.get(slug, 0.0))
        et = etiquetas.get(slug) or PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug)
        cur.execute(
            f"INSERT INTO precios (insumo, etiqueta, {col_q}) VALUES (%s, %s, %s)",
            (slug, et, round(pr, 4)),
        )
    conn.commit()
    logger.info("Tabla precios migrada a %s insumos canónicos.", len(PRECIOS_INSUMOS_CANONICOS_ORDEN))
    try:
        sync_precios_table_to_formula_price_row(conn, normalizar_fn)
    except Exception as exc:
        logger.warning(
            "Tras migrar precios canónicos, no se pudo alinear fila Precio en formula_rows: %s",
            exc,
            exc_info=True,
        )


def _es_columna_costo_formula(c):
    n = str(c).lower().strip()
    if n == "etapa":
        return False
    return (
        "costo_x_tonelada" in n
        or n == "costo_x_kg"
        or ("costo" in n and "tonelada" in n)
        or (n.startswith("costo_x_") and "kg" in n)
    )


def _asegurar_tabla_precios(conn):
    """Tabla ``precios`` debe existir (baseline). Solo normalización de datos legacy."""
    _reparar_esquema_tabla_precios(conn)
    _asegurar_columnas_iva_precios(conn)


def _sincronizar_insumos_precios_desde_formulas(conn, normalizar_fn):
    """
    Mantiene exactamente los insumos canónicos en `precios` (sin duplicar por nombre).
    Migra datos legacy la primera vez; luego solo asegura filas y columna etiqueta.

    API pública: :func:`ensure_canonical_precios_rows`. Tras escribir ``precios``,
    llamar :func:`sync_precios_table_to_formula_price_row`.
    """
    _asegurar_columna_etiqueta_precios(conn)
    if _precios_tabla_necesita_migracion_canonica(conn):
        _migrar_tabla_precios_a_canonicos(conn, normalizar_fn)
        return
    cur = conn.cursor()
    col_precio = _precios_columna_precio(conn)
    col_q = f'"{col_precio}"' if " " in col_precio or "(" in col_precio else col_precio
    for slug in PRECIOS_INSUMOS_CANONICOS_ORDEN:
        cur.execute("SELECT 1 FROM precios WHERE insumo = %s", (slug,))
        if cur.fetchone():
            continue
        et = PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug)
        pr = _DEFAULT_PRECIOS_POR_SLUG.get(slug, 0.0)
        cur.execute(
            f"INSERT INTO precios (insumo, etiqueta, {col_q}) VALUES (%s, %s, %s)",
            (slug, et, round(float(pr), 4)),
        )
    conn.commit()


def ensure_canonical_precios_rows(conn, normalizar_fn) -> None:
    """
    Asegura filas canónicas en la tabla ``precios`` (migración o INSERT de slugs).

    Llamar al entrar a pantallas que muestran precios o formulación. Equivalente a la
    implementación interna ``_sincronizar_insumos_precios_desde_formulas``.
    """
    _sincronizar_insumos_precios_desde_formulas(conn, normalizar_fn)


def upsert_canonical_base_price(
    conn,
    col_precio_quoted: str,
    slug: str,
    precio_base: float,
    *,
    etiqueta_si_insert: str,
) -> None:
    """
    UPSERT de precio **base** (sin IVA) para un slug canónico en ``precios``.

    Mecanismo oficial para escrituras **fila Precio / formulación → tabla precios**
    (parcial). La pantalla dedicada de precios usa ``upsert_precio_insumo_completo`` en
    el repositorio de alimentación (incluye IVA y etiqueta).
    """
    from repositories import alimentacion_repository as _alim_repo

    _alim_repo.upsert_precio_insumo_parcial(
        conn,
        col_precio_quoted,
        slug,
        precio_base,
        etiqueta_si_insert=etiqueta_si_insert,
    )


def _precios_pmap_desde_tabla(conn, normalizar_fn) -> dict:
    """normalizar(texto_insumo) -> precio numérico desde la tabla ``precios``."""
    dfp = fetch_precios_dataframe(conn)
    if dfp.empty:
        return {}
    dcols = {str(c).strip().lower(): c for c in dfp.columns}
    col_ins = (
        dcols.get("insumo")
        or dcols.get("ingrediente")
        or dcols.get("nombre")
        or dcols.get("producto")
    )
    col_precio_n = _precios_columna_precio(conn)
    col_p = dcols.get(str(col_precio_n).strip().lower())
    if not col_p:
        for c in dfp.columns:
            lc = str(c).strip().lower()
            if col_ins and lc == str(col_ins).strip().lower():
                continue
            if "precio" in lc:
                col_p = c
                break
    if not col_ins or not col_p:
        return {}
    pmap = {}
    for _, r in dfp.iterrows():
        k = normalizar_fn(str(r[col_ins]))
        try:
            pmap[k] = float(str(r[col_p]).replace(",", "."))
        except (ValueError, TypeError):
            pmap[k] = 0.0
    return pmap


def _soft_warn_precios_vs_formula_price_row(conn, normalizar_fn) -> None:
    """
    Validaciones suaves tras sync precios→fila: slugs sin columna, celdas vs tabla.
    """
    if not _fmx.table_formula_rows_exists(conn):
        return
    pmap = _precios_pmap_desde_tabla(conn, normalizar_fn)
    df, _ = _fmx.wide_dataframe_from_storage(
        conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
    )
    if df.empty:
        return
    col_etapa = next((c for c in df.columns if normalizar_fn(c) == "etapa"), "etapa")
    if col_etapa not in df.columns:
        return
    mask = df[col_etapa].astype(str).str.lower().str.strip().str.startswith("precio")
    if not mask.any():
        logger.warning(
            "precios/sync: no hay fila cuya etapa empiece por 'precio' en formula_rows; "
            "no se puede validar alineación."
        )
        return

    slugs_con_columna: set[str] = set()
    for col in df.columns:
        if normalizar_fn(col) == "etapa" or _es_columna_costo_formula(col):
            continue
        slug = _insumo_precio_key(col, normalizar_fn)
        if slug not in _PRECIOS_INSUMOS_CANONICAL_SET:
            try:
                v = float(df.loc[mask, col].iloc[0])
            except (ValueError, TypeError, IndexError):
                v = 0.0
            if abs(v) > 1e-9:
                logger.warning(
                    "precios/sync: columna %r en fila Precio no mapea a slug canónico "
                    "conocido pero tiene valor %s (revisar alias o contrato).",
                    col,
                    v,
                )
            continue
        slugs_con_columna.add(slug)
        precio_tabla = pmap.get(slug)
        if precio_tabla is None:
            precio_tabla = pmap.get(normalizar_fn(str(col)), 0.0)
        try:
            precio_tabla = float(precio_tabla or 0.0)
        except (ValueError, TypeError):
            precio_tabla = 0.0
        try:
            celda = float(df.loc[mask, col].iloc[0])
        except (ValueError, TypeError, IndexError):
            celda = 0.0
        if abs(celda - precio_tabla) > 0.05:
            logger.warning(
                "precios vs fila Precio tras sync: slug=%r tabla=%.4f celda=%.4f",
                slug,
                precio_tabla,
                celda,
            )

    for slug in _PRECIOS_INSUMOS_CANONICAL_SET:
        if slug in slugs_con_columna:
            continue
        pt = pmap.get(slug)
        if pt is None:
            for k, v in pmap.items():
                if _slug_insumo_precio_desde_texto(k, normalizar_fn) == slug:
                    pt = v
                    break
        try:
            pt = float(pt or 0.0)
        except (ValueError, TypeError):
            pt = 0.0
        if abs(pt) > 1e-9:
            logger.warning(
                "precios: slug canónico %r tiene valor en tabla (%.4f) pero no hay "
                "columna correspondiente en la fila Precio de la matriz.",
                slug,
                pt,
            )


def sync_precios_table_to_formula_price_row(conn, normalizar_fn) -> None:
    """
    Mecanismo oficial **precios (tabla) → fila Precio (formula_rows)**.

    Llamar tras ``upsert_precio_insumo_completo`` / cualquier escritura a ``precios``
    que deba reflejarse en la grilla. Registra warning si falla o si la validación
    posterior detecta desalineación.
    """
    try:
        _aplicar_precios_tabla_a_fila_formulas(conn, normalizar_fn)
    except Exception as e:
        logger.warning(
            "sync_precios_table_to_formula_price_row: no se pudo copiar precios a "
            "formula_rows (posible desalineación precios/grilla): %s",
            e,
            exc_info=True,
        )
        return
    _soft_warn_precios_vs_formula_price_row(conn, normalizar_fn)


def _aplicar_precios_tabla_a_fila_formulas(conn, normalizar_fn):
    """
    Copia precios de la tabla ``precios`` hacia la fila Precio en ``formula_rows`` (sin DDL).

    Usar desde fuera solo vía ``sync_precios_table_to_formula_price_row``.
    """
    if not _fmx.table_formula_rows_exists(conn):
        return

    pmap = _precios_pmap_desde_tabla(conn, normalizar_fn)
    if not pmap:
        return

    df, _ = _fmx.wide_dataframe_from_storage(
        conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
    )
    if df.empty:
        return
    col_etapa = next((c for c in df.columns if normalizar_fn(c) == "etapa"), "etapa")
    if col_etapa not in df.columns:
        return
    mask = df[col_etapa].astype(str).str.lower().str.strip().str.startswith("precio")
    if not mask.any():
        return
    for col in df.columns:
        if normalizar_fn(col) == "etapa":
            continue
        if _es_columna_costo_formula(col):
            continue
        k = _insumo_precio_key(col, normalizar_fn)
        precio = pmap.get(k)
        if precio is None:
            precio = pmap.get(normalizar_fn(str(col)), 0.0)
        try:
            precio = round(float(precio), 2)
        except (ValueError, TypeError):
            precio = 0.0
        df.loc[mask, col] = precio
    _fmx.replace_from_wide_dataframe(conn, df)
