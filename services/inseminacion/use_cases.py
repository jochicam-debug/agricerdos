"""
Orquestación del dominio inseminación (casos de uso).

Validación, normalización, pandas y llamadas al repositorio; ``commit``/``rollback`` aquí
cuando la operación sea transaccional (igual que ``services.nacimientos.use_cases``).

Las rutas HTTP deben preferir ``with db_conn() as conn:`` y delegar aquí; este módulo
puede abrir ``db_conn()`` propio solo cuando orquesta varios pasos sin recibir ``conn``
(p. ej. auditoría de preñez semanal).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

import pandas as pd
import psycopg2

from db.connection import db_conn
from repositories import inseminacion_repository as repo
from services.inseminacion.domain import (
    estadisticas_inseminacion_preparar_respuesta,
    informe_madres_inseminadas_preparar,
    normalizar_madre_valor,
    preparar_filas_extracciones_semen_intercaladas,
    ver_inseminacion_preparar_contexto,
)
from utils.repro_validation import (
    mensajes_validacion_inseminacion,
    validar_fila_inseminacion_carga,
)


# --- normalizar madres ---


def run_normalizar_madres(conn) -> list[tuple[str, str]]:
    """Devuelve lista de (mensaje, categoría flash)."""
    rows = repo.fetch_all_inseminacion_singular(conn)
    meta_cols = {m[0].lower() for m in repo.fetch_inseminacion_columns_metadata(conn)}
    if "madre" not in meta_cols:
        return [("❌ La tabla 'inseminacion' no contiene una columna 'madre'", "danger")]
    if "id" not in meta_cols:
        return [
            (
                "❌ La tabla 'inseminacion' debe tener una columna 'id' como clave primaria para normalizar.",
                "danger",
            )
        ]
    if not rows:
        return [("ℹ️ No había valores para normalizar en 'madre'.", "info")]
    df = pd.DataFrame(rows)
    df["madre_normalizada"] = df["madre"].apply(normalizar_madre_valor)
    cambios = df[df["madre"] != df["madre_normalizada"]][["id", "madre_normalizada"]]
    if cambios.empty:
        return [("ℹ️ No había valores para normalizar en 'madre'.", "info")]
    pairs = [(row["madre_normalizada"], int(row["id"])) for _, row in cambios.iterrows()]
    try:
        repo.executemany_update_madre_inseminacion(conn, pairs)
        conn.commit()
        return [
            (f"✅ Columna 'madre' normalizada correctamente en {len(pairs)} registros.", "success")
        ]
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return [(f"❌ Error al normalizar madres en la base de datos: {e}", "danger")]


# --- nueva inseminación ---


def _safe_get(lst: list, idx: int, default: str = "") -> str:
    try:
        return lst[idx] if idx < len(lst) else default
    except Exception:
        return default


def run_nueva_inseminacion_post(
    conn,
    fechas: list,
    madres: list,
    padrillos: list,
    llegos: list,
    ias: list,
    observs: list,
) -> dict[str, Any]:
    """
    Retorno:
      - {"kind": "redirect_ver", "flashes": [...]}
      - {"kind": "render_nueva", "flashes": [...]}
    """
    flashes: list[tuple[str, str]] = []

    n = max(len(fechas), len(madres), len(padrillos), len(llegos), len(ias), len(observs), 10)
    n = min(n, 10)

    colnames = set()
    numeric_cols: set[str] = set()
    observaciones_es_texto = True
    col_ia = None
    try:
        for col_name, data_type in repo.fetch_inseminacion_columns_metadata(conn):
            low = col_name.lower()
            colnames.add(low)
            if low in ("repitio", "aborto", "llego_a_parto") and data_type in (
                "real",
                "double precision",
                "integer",
                "numeric",
                "smallint",
            ):
                numeric_cols.add(low)
            if low == "observaciones" and data_type not in (
                "text",
                "character varying",
                "varchar",
            ):
                observaciones_es_texto = False
        for candidate in ("inseminaciones", "inseminacion", "ia", "n_inseminaciones"):
            if candidate in colnames:
                col_ia = candidate
                break
    except Exception:
        col_ia = None
        numeric_cols = set()
        observaciones_es_texto = True

    inserts: list[tuple[Any, ...]] = []
    errores: list[str] = []
    omitidas_vacias = 0

    cur_val = conn.cursor()
    try:
        for i in range(n):
            fecha_insem = _safe_get(fechas, i, "").strip()
            madre_raw = _safe_get(madres, i, "").strip()
            padrillo = _safe_get(padrillos, i, "").strip() or None
            llego_sel = _safe_get(llegos, i, "").strip()
            ia_raw = _safe_get(ias, i, "").strip()
            obs_raw = _safe_get(observs, i, "").strip()

            if not fecha_insem and not madre_raw and not padrillo and not llego_sel and not ia_raw and not obs_raw:
                omitidas_vacias += 1
                continue

            if not fecha_insem or not madre_raw:
                errores.append(f"Fila {i+1}: falta {'fecha' if not fecha_insem else 'madre'}.")
                continue

            if not re.fullmatch(r"\d+", madre_raw):
                errores.append(f"Fila {i+1}: la madre debe ser un entero (solo dígitos).")
                continue
            madre_num = int(madre_raw)

            try:
                fecha_obj = datetime.strptime(fecha_insem, "%Y-%m-%d")
                fecha_insem_date = fecha_obj.date()
            except Exception:
                errores.append(f"Fila {i+1}: fecha inválida (formato esperado YYYY-MM-DD).")
                continue

            errs_ia = validar_fila_inseminacion_carga(
                cur_val,
                linea=i + 1,
                madre_num=madre_num,
                madre_raw=madre_raw,
                fecha_ia=fecha_insem_date,
            )
            if errs_ia:
                errores.extend(errs_ia)
                continue

            fecha_parto_date = (fecha_obj + timedelta(days=115)).date()

            llego_a_parto = None if not llego_sel else "no"
            repitio = None if not llego_sel else "no"
            aborto = None if not llego_sel else "no"
            observaciones = obs_raw.strip() or None

            if llego_sel == "Sí":
                llego_a_parto = "si"
            elif llego_sel == "No":
                llego_a_parto = "no"
            elif llego_sel == "Repitió":
                repitio = "si"
                llego_a_parto = "no"
            elif llego_sel == "Aborto":
                aborto = "si"
                llego_a_parto = "no"
            elif llego_sel == "Murió":
                llego_a_parto = "no"
                observaciones = f"Murió - {observaciones}" if observaciones else "Murió"

            if ia_raw:
                if not re.fullmatch(r"\d+", ia_raw):
                    errores.append(f"Fila {i+1}: 'inseminaciones' debe ser un entero (1,2,3...).")
                    continue
                ia_val = int(ia_raw)
            else:
                ia_val = None

            dias_caidos = "–"

            def to_val(v, col):
                if v is None:
                    return None
                if col in numeric_cols:
                    return 1 if v == "si" else 0
                return v

            llego_val = to_val(llego_a_parto, "llego_a_parto")
            repitio_val = to_val(repitio, "repitio")
            aborto_val = to_val(aborto, "aborto")

            if col_ia:
                inserts.append(
                    (
                        fecha_insem_date,
                        madre_num,
                        fecha_parto_date,
                        padrillo,
                        llego_val,
                        repitio_val,
                        aborto_val,
                        dias_caidos,
                        observaciones,
                        ia_val,
                    )
                )
            else:
                inserts.append(
                    (
                        fecha_insem_date,
                        madre_num,
                        fecha_parto_date,
                        padrillo,
                        llego_val,
                        repitio_val,
                        aborto_val,
                        dias_caidos,
                        observaciones,
                    )
                )
    finally:
        try:
            cur_val.close()
        except Exception:
            pass

    if errores:
        for e in errores[:8]:
            flashes.append((f"❌ {e}", "danger"))
        if len(errores) > 8:
            flashes.append(
                (
                    f"⚠️ Se omitieron {len(errores) - 8} errores adicionales para no saturar la pantalla.",
                    "warning",
                )
            )
        return {"kind": "render_nueva", "flashes": flashes}

    if not inserts:
        flashes.append(
            ("⚠️ No se detectaron filas completas para guardar (fecha + madre).", "warning")
        )
        return {"kind": "render_nueva", "flashes": flashes}

    if not observaciones_es_texto:
        flashes.append(
            (
                "❌ La columna 'observaciones' en la tabla inseminacion es de tipo numérico. "
                "Para guardar texto (ej: sangre), ejecutá en PostgreSQL: "
                "ALTER TABLE inseminacion ALTER COLUMN observaciones TYPE text USING observaciones::text;",
                "danger",
            )
        )
        return {"kind": "render_nueva", "flashes": flashes}

    try:
        repo.insert_inseminacion_batch(conn, col_ia, inserts)
        conn.commit()
        flashes.append(
            (f"✅ Se registraron {len(inserts)} inseminaciones correctamente.", "success")
        )
        if omitidas_vacias:
            flashes.append(
                (f"ℹ️ Se ignoraron {omitidas_vacias} filas completamente vacías.", "info")
            )
        return {"kind": "redirect_ver", "flashes": flashes}
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        flashes.append((f"❌ Error al guardar las inseminaciones en la base de datos: {e}", "danger"))
        return {"kind": "render_nueva", "flashes": flashes}


# --- estadísticas ---


def build_estadisticas_context(conn, request_args) -> dict[str, Any]:
    df = pd.DataFrame(repo.fetch_all_inseminacion_singular(conn))
    objetivos = pd.DataFrame(repo.fetch_all_objetivos(conn))
    desde = request_args.get("desde")
    hasta = request_args.get("hasta")
    tipo = request_args.get("tipo", "Total")
    frecuencia = request_args.get("frecuencia", "semanal")
    return estadisticas_inseminacion_preparar_respuesta(
        df, objetivos, desde, hasta, tipo, frecuencia
    )


# --- editar ---


def _empty_str_none(v):
    if v is None:
        return None
    s = str(v).strip()
    return None if s == "" else s


def _float_or_none(v):
    s = _empty_str_none(v)
    if s is None:
        return None
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _repitio_real(v):
    s = _empty_str_none(v)
    if s is None:
        return None
    low = s.lower()
    if low in ("sí", "si", "s", "yes", "y"):
        return 1.0
    if low in ("no", "n"):
        return 0.0
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _observaciones_val(v):
    s = _empty_str_none(v)
    if s is None:
        return None
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return s


def _limpiar_val(v):
    return "" if pd.isna(v) else str(v).strip()


def build_editar_evento_dict(row: dict[str, Any]) -> dict[str, str]:
    s = pd.Series(row)
    try:
        _fp = row.get("fecha_parto")
        if _fp is None or (isinstance(_fp, float) and pd.isna(_fp)) or str(_fp).strip() in ("", "nan"):
            _fp = row.get("fechaparto")
        fecha_str = (
            pd.to_datetime(s.get("fecha")).strftime("%Y-%m-%d") if pd.notna(s.get("fecha")) else ""
        )
        fecha_parto_str = pd.to_datetime(_fp).strftime("%Y-%m-%d") if pd.notna(_fp) else ""
    except Exception:
        fecha_str = ""
        fecha_parto_str = ""

    llego = row.get("llego_a_parto")
    if llego is None or (isinstance(llego, float) and pd.isna(llego)):
        llego = row.get("llegoaparto")

    return {
        "Fecha": fecha_str,
        "Madre": _limpiar_val(row.get("madre")),
        "Fecha Parto": fecha_parto_str,
        "Padrillo": _limpiar_val(row.get("padrillo")),
        "Llego a parto": _limpiar_val(llego),
        "Repitió": _limpiar_val(row.get("repitio")),
        "Aborto": _limpiar_val(row.get("aborto")),
        "Observaciones": _limpiar_val(row.get("observaciones")),
    }


def run_editar_inseminacion_post(
    conn,
    inseminacion_id: int,
    tabla_ia: str,
    pk_col: str,
    form: dict[str, Any],
) -> dict[str, Any]:
    """
    Retorno:
      {"kind": "redirect_ver", "resaltar": id, "flashes": [(msg, cat), ...]}
      {"kind": "redirect_editar", "flashes": [...]}
    """
    flashes: list[tuple[str, str]] = []
    fecha = form.get("fecha")
    madre = form.get("madre") or ""
    fecha_parto = form.get("fecha_parto")
    padrillo = form.get("padrillo") or ""
    llego_parto = form.get("llego_parto") or ""
    repitio_raw = form.get("Repitió")
    aborto = form.get("Aborto") or ""
    observaciones_raw = form.get("observaciones")

    madre_sql = _float_or_none(madre)
    repitio = _repitio_real(repitio_raw)
    observaciones = _observaciones_val(observaciones_raw)

    fecha_sql = None
    fecha_parto_sql = None

    try:
        if fecha:
            fecha_sql = datetime.strptime(fecha, "%Y-%m-%d").date()
    except Exception:
        return {
            "kind": "redirect_editar",
            "flashes": [("❌ Fecha de inseminación inválida.", "danger")],
        }

    try:
        if fecha_parto:
            fecha_parto_sql = datetime.strptime(fecha_parto, "%Y-%m-%d").date()
    except Exception:
        return {
            "kind": "redirect_editar",
            "flashes": [("❌ Fecha de parto inválida.", "danger")],
        }

    if not fecha_sql:
        return {
            "kind": "redirect_editar",
            "flashes": [("❌ La fecha de inseminación es obligatoria.", "danger")],
        }

    madre_raw = (form.get("madre") or "").strip()
    try:
        madre_num_val = int(madre_sql) if madre_sql is not None else None
    except (TypeError, ValueError):
        madre_num_val = None

    cur_val = conn.cursor()
    try:
        if madre_num_val is not None:
            msgs_ia = mensajes_validacion_inseminacion(
                cur_val,
                madre_num_val,
                madre_raw or str(madre_num_val),
                fecha_sql,
                tabla=tabla_ia,
                pk_col=pk_col,
                exclude_pk=inseminacion_id,
            )
            if msgs_ia:
                for m in msgs_ia[:6]:
                    flashes.append((f"❌ {m}", "danger"))
                return {"kind": "redirect_editar", "flashes": flashes}
    finally:
        try:
            cur_val.close()
        except Exception:
            pass

    try:
        repo.update_inseminacion_event(
            conn,
            tabla_ia,
            pk_col,
            inseminacion_id,
            fecha_sql,
            madre_sql,
            fecha_parto_sql,
            padrillo,
            llego_parto,
            repitio,
            aborto,
            observaciones,
        )
        conn.commit()
        return {
            "kind": "redirect_ver",
            "resaltar": inseminacion_id,
            "flashes": [("✔️ Cambios guardados correctamente.", "success")],
        }
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return {
            "kind": "redirect_editar",
            "flashes": [(f"❌ Error al guardar cambios: {e}", "danger")],
        }


# --- eliminar ---


def run_eliminar_inseminacion(conn, inseminacion_id: int, tabla_ia: str, pk_col: str) -> list[tuple[str, str]]:
    if not repo.select_pk_exists(conn, tabla_ia, pk_col, inseminacion_id):
        return [("❌ Registro de inseminación no encontrado.", "danger")]
    try:
        repo.delete_by_pk(conn, tabla_ia, pk_col, inseminacion_id)
        conn.commit()
        return [("✅ Evento eliminado correctamente.", "success")]
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return [(f"❌ Error al eliminar evento: {e}", "danger")]


def resolve_inseminacion_tabla_y_pk(conn) -> tuple[str, str] | None:
    """Resuelve tabla de IA y columna PK; ``None`` si falta tabla o PK reconocible."""
    from utils.repro_normalization import get_inseminacion_pk_column, get_inseminacion_table_name

    tabla_ia = get_inseminacion_table_name(conn)
    if not tabla_ia:
        return None
    pk_col = get_inseminacion_pk_column(conn, tabla_ia)
    if not pk_col:
        return None
    return tabla_ia, pk_col


def resolve_tabla_insem_para_listado(conn) -> str:
    """
    Nombre de tabla para el listado principal. Prioriza ``get_inseminacion_table_name``
    (misma regla que ``read_inseminacion_dataframe``); solo si devuelve None se usa
    fallback por existencia en public (evitar URL rota antes de crear tabla).
    """
    from utils.repro_normalization import get_inseminacion_table_name

    tabla = get_inseminacion_table_name(conn)
    if tabla:
        return tabla
    return "inseminaciones" if repo.public_table_exists(conn, "inseminaciones") else "inseminacion"


# --- ver inseminación ---


def run_ver_inseminacion(conn, tabla_insem: str, pk_ia_raw: Optional[str], request_args) -> Any:
    rows_ins = repo.fetch_all_rows_as_dicts(conn, tabla_insem)
    rows_nac = repo.fetch_all_nacimientos(conn)
    df = pd.DataFrame(rows_ins)
    df_nac = pd.DataFrame(rows_nac)
    if df.empty:
        return {
            "empty": True,
            "template_ctx": {
                "datos": [],
                "columnas": [],
                "advertencias_sin_parto": [],
                "advertencias_alto_dnp": [],
                "umbrales_alertas": {
                    "min_ins_sin_parto": 2,
                    "min_ias": 2,
                    "min_dnp_total": 60,
                    "min_dnp_avg": 30,
                },
            },
        }
    ctx = ver_inseminacion_preparar_contexto(df, df_nac, pk_ia_raw, tabla_insem, request_args)
    if isinstance(ctx, tuple):
        return {"error_tuple": ctx}
    return {"empty": False, "template_ctx": ctx}


# --- informe madres ---


def run_informe_madres_inseminadas(conn) -> Any:
    df = pd.DataFrame(repo.fetch_all_inseminacion_singular(conn))
    df_madres = pd.DataFrame(repo.fetch_all_madres(conn))
    if df.empty:
        return {
            "empty": True,
            "template_ctx": {
                "informe": {},
                "semanas": [],
                "rangos": {},
                "total_madres": 0,
                "promedio_semana": 0,
            },
        }
    res = informe_madres_inseminadas_preparar(df, df_madres)
    if isinstance(res, dict) and res.get("status") == 400:
        return {"error": res.get("error", ""), "status": 400}
    return {"empty": False, "template_ctx": res}


def run_auditoria_preniez_semanal_page(request_args) -> dict[str, Any]:
    """
    Contexto completo para ``inseminacion/auditoria_preniez.html``.
    Usa ``db_conn()`` internamente (dos lecturas acotadas).
    """
    from services.repro_tasa_preniez_semanal import (
        auditar_semana_tasa_preniez,
        normalizar_entrada_semana_ia_iso,
        obtener_semanas_disponibles,
        preparar_auditoria_semana_contexto_jinja,
    )

    log = logging.getLogger(__name__)
    audit = None
    error = None
    error_mensaje = None
    semanas_disponibles: list = []

    try:
        with db_conn() as conn:
            semanas_disponibles = obtener_semanas_disponibles(conn)
    except Exception:
        log.exception("auditoria_preniez_semanal semanas")
        error_mensaje = "No se pudo leer la tabla de inseminación."
        return {
            "audit": None,
            "semanas_disponibles": semanas_disponibles,
            "semana_seleccionada": "",
            "error": error,
            "error_mensaje": error_mensaje,
        }

    if not semanas_disponibles:
        return {
            "audit": None,
            "semanas_disponibles": [],
            "semana_seleccionada": "",
            "error": "No hay fechas de inseminación disponibles.",
            "error_mensaje": error_mensaje,
        }

    valid_values = {s["value"] for s in semanas_disponibles}
    sem_param_raw = (request_args.get("semana") or "").strip()
    ejecutar_auditoria = True

    if not sem_param_raw:
        semana_seleccionada = semanas_disponibles[0]["value"]
    else:
        sem_param = normalizar_entrada_semana_ia_iso(sem_param_raw)
        if sem_param not in valid_values:
            error = "Semana no válida o no disponible"
            semana_seleccionada = semanas_disponibles[0]["value"]
            ejecutar_auditoria = False
        else:
            semana_seleccionada = sem_param

    if ejecutar_auditoria:
        try:
            with db_conn() as conn:
                raw = auditar_semana_tasa_preniez(conn, semana_ia_iso=semana_seleccionada)
                audit = preparar_auditoria_semana_contexto_jinja(raw)
        except Exception:
            log.exception("auditoria_preniez_semanal")
            error_mensaje = (
                "No se pudo generar la auditoría. Revise la conexión a la base "
                "y los datos de inseminación y nacimientos."
            )

    return {
        "audit": audit,
        "semanas_disponibles": semanas_disponibles,
        "semana_seleccionada": semana_seleccionada,
        "error": error,
        "error_mensaje": error_mensaje,
    }


# --- extracciones semen (POST procesamiento dentro de transacción db_conn) ---


def process_extracciones_post(
    conn,
    fechas: list,
    padrillos: list,
    cants: list,
    dosis_list: list,
) -> tuple[list[tuple[str, str]], int]:
    """Devuelve (flashes, guardados)."""

    def _pad(lst, size):
        lst = list(lst or [])
        while len(lst) < size:
            lst.append("")
        return lst

    n = min(5, max(len(fechas), len(padrillos), len(cants), len(dosis_list), 1))
    fechas = _pad(fechas, n)
    padrillos = _pad(padrillos, n)
    cants = _pad(cants, n)
    dosis_list = _pad(dosis_list, n)

    flashes: list[tuple[str, str]] = []
    advertencias: list[str] = []
    guardados = 0

    for i in range(n):
        fecha_str = (fechas[i] or "").strip()
        padrillo = (padrillos[i] or "").strip()
        cant_str = (cants[i] or "").strip()
        dosis_str = (dosis_list[i] or "").strip()

        if not fecha_str and not padrillo and not cant_str and not dosis_str:
            continue

        if not fecha_str or not padrillo:
            advertencias.append(f"Fila {i + 1}: requiere fecha y padrillo.")
            continue

        try:
            fecha_dt = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            advertencias.append(f"Fila {i + 1}: fecha inválida.")
            continue

        cant_val = None
        if cant_str:
            try:
                cant_val = float(cant_str.replace(",", "."))
            except ValueError:
                advertencias.append(f"Fila {i + 1}: cantidad extraída inválida.")
                continue

        dosis_val = None
        if dosis_str:
            try:
                dosis_val = int(float(dosis_str.replace(",", ".")))
            except ValueError:
                advertencias.append(f"Fila {i + 1}: dosis inválida.")
                continue

        repo.insert_extraccion_semen(conn, fecha_dt, padrillo, cant_val, dosis_val)
        guardados += 1

    for msg in advertencias[:5]:
        flashes.append((msg, "warning"))
    if len(advertencias) > 5:
        flashes.append((f"… y {len(advertencias) - 5} aviso(s) más.", "warning"))
    if guardados:
        flashes.append((f"Se registraron {guardados} extracción(es).", "success"))
    elif not advertencias:
        flashes.append(("No se guardó ninguna fila (filas vacías).", "info"))

    return flashes, guardados


def build_extracciones_list_rows(conn, filtro_q: str) -> tuple[list, bool]:
    lista = repo.fetch_extracciones_semen(conn, filtro_q if filtro_q else None)
    if filtro_q:
        filas = []
        for r in lista:
            dosis_v = r.get("dosis")
            cant_v = r.get("cantidad_extraida")
            filas.append(
                {
                    "tipo": "evento",
                    "id": r.get("id"),
                    "resumen": "",
                    "fecha": r.get("fecha"),
                    "padrillo": (r.get("padrillo") or ""),
                    "cantidad_extraida": float(cant_v) if cant_v is not None else None,
                    "promedio_semanal_cantidad": None,
                    "dosis": int(dosis_v) if dosis_v is not None else None,
                    "promedio_semanal_dosis": None,
                }
            )
        return filas, False
    filas = preparar_filas_extracciones_semen_intercaladas(lista)
    return filas, True


# --- catálogo padrillos ---


def run_listado_padrillos_post(
    conn,
    codigo: str,
    nombre: Optional[str],
    raza: Optional[str],
    observaciones: Optional[str],
    activo: bool,
) -> tuple[bool, list[tuple[str, str]]]:
    """(insert_ok, flashes). insert_ok False → no insert (validación o duplicado)."""
    flashes: list[tuple[str, str]] = []
    if not codigo:
        flashes.append(("El código es obligatorio.", "warning"))
        return False, flashes
    try:
        repo.insert_catalogo_padrillo(conn, codigo, nombre, raza, observaciones, activo)
        flashes.append(("Padrillo agregado.", "success"))
        return True, flashes
    except psycopg2.IntegrityError:
        flashes.append(("Ya existe un padrillo con ese código.", "danger"))
        return False, flashes


def run_padrillo_editar_post(
    conn,
    pid: int,
    codigo: str,
    nombre: Optional[str],
    raza: Optional[str],
    observaciones: Optional[str],
    activo: bool,
) -> tuple[Literal["ok", "validation", "missing_row", "integrity"], list[tuple[str, str]]]:
    flashes: list[tuple[str, str]] = []
    if not codigo:
        flashes.append(("El código es obligatorio.", "warning"))
        return "validation", flashes
    try:
        n = repo.update_catalogo_padrillo(conn, pid, codigo, nombre, raza, observaciones, activo)
        if n == 0:
            return "missing_row", flashes
        flashes.append(("Padrillo actualizado.", "success"))
        return "ok", flashes
    except psycopg2.IntegrityError:
        flashes.append(("Ya existe otro padrillo con ese código.", "danger"))
        return "integrity", flashes
