"""
Casos de uso terminación: transacciones y orquestación de escrituras.

Consumido por ``routes/terminacion``; ``commit``/``rollback`` vía ``db_conn()``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Sequence, TypedDict, Union

from db.connection import db_conn
from repositories import terminacion_repository as terminacion_repo
from utils.repro_validation import validar_fecha_operativa

from . import domain_charts_estadisticas as charts_estadisticas
from . import domain_charts_listado as charts_listado
from . import domain_estadisticas as dom_estadisticas
from . import domain_editar as dom_editar
from . import domain_listado as dom_listado
from .domain_estadisticas import EstadisticasTerminacionPrepFail


class AgregarTerminacionPostResult(TypedDict):
    next: Literal["agregar", "ver"]
    flashes: list[tuple[str, str]]


class VerTerminacionEmpty(TypedDict):
    mode: Literal["empty"]


class VerTerminacionOk(TypedDict):
    mode: Literal["ok"]
    datos: list[Any]
    grafico_cantidad: str
    grafico_peso: str


class VerTerminacionErrorRead(TypedDict):
    mode: Literal["error_read"]
    body: str
    status: int


class VerTerminacionErrorProcess(TypedDict):
    mode: Literal["error_process"]
    body: str
    status: int


VerTerminacionContextResult = Union[
    VerTerminacionEmpty,
    VerTerminacionOk,
    VerTerminacionErrorRead,
    VerTerminacionErrorProcess,
]


class EstadisticasTerminacionError(TypedDict):
    mode: Literal["error"]
    body: str
    status: int


class EstadisticasTerminacionOk(TypedDict):
    mode: Literal["ok"]
    img_cant_sem: str
    img_cant_mes: str
    img_peso_sem: str
    img_peso_mes: str


EstadisticasTerminacionContextResult = Union[
    EstadisticasTerminacionError,
    EstadisticasTerminacionOk,
]


class EditarTerminacionLoadNotFound(TypedDict):
    mode: Literal["not_found"]
    body: str
    status: int


class EditarTerminacionLoadErrorRead(TypedDict):
    mode: Literal["error_read"]
    body: str
    status: int


class EditarTerminacionLoadOk(TypedDict):
    mode: Literal["ok"]
    df: Any
    evento: dict[str, Any]


EditarTerminacionLoadResult = Union[
    EditarTerminacionLoadNotFound,
    EditarTerminacionLoadErrorRead,
    EditarTerminacionLoadOk,
]


def _pad(lst: list, size: int) -> list:
    lst = list(lst)
    while len(lst) < size:
        lst.append("")
    return lst


def _parse_fecha_iso(s: str):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Fecha inválida. Usá el selector de fecha.")


def _safe_int(s: str):
    s = (s or "").strip()
    if s == "":
        return None
    try:
        return int(float(s.replace(",", ".")))
    except Exception:
        raise ValueError("Cantidad inválida.")


def _safe_float(s: str):
    s = (s or "").strip()
    if s == "":
        return None
    try:
        return float(s.replace(",", "."))
    except Exception:
        raise ValueError("Peso inválido.")


def run_agregar_terminacion_post(form_lists: dict[str, list]) -> AgregarTerminacionPostResult:
    """
    Alta múltiple desde listas de formulario (misma semántica que la ruta histórica).

    ``form_lists`` espera claves ``fecha_ingreso[]``, ``cantidad[]``, ``peso[]``,
    ``pistas[]``, ``observaciones[]``.
    """
    fechas = form_lists.get("fecha_ingreso[]") or []
    cantidades = form_lists.get("cantidad[]") or []
    pesos = form_lists.get("peso[]") or []
    pistas_list = form_lists.get("pistas[]") or []
    observaciones_list = form_lists.get("observaciones[]") or []

    n = max(
        len(fechas),
        len(cantidades),
        len(pesos),
        len(pistas_list),
        len(observaciones_list),
        0,
    )

    fechas = _pad(fechas, n)
    cantidades = _pad(cantidades, n)
    pesos = _pad(pesos, n)
    pistas_list = _pad(pistas_list, n)
    observaciones_list = _pad(observaciones_list, n)

    guardados = 0
    errores: list[str] = []
    filas_vacias = 0

    try:
        with db_conn() as conn:
            for i in range(n):
                fecha_raw = (fechas[i] or "").strip()
                cantidad_raw = (cantidades[i] or "").strip()
                peso_raw = (pesos[i] or "").strip()
                pistas_raw = (pistas_list[i] or "").strip()
                obs_raw = (observaciones_list[i] or "").strip()

                if not any([fecha_raw, cantidad_raw, peso_raw, pistas_raw, obs_raw]):
                    filas_vacias += 1
                    continue

                if not (fecha_raw and cantidad_raw and peso_raw and pistas_raw):
                    errores.append(
                        f"Fila {i + 1}: incompleta (se requiere fecha, cantidad, peso y pistas)."
                    )
                    continue

                try:
                    fecha_date = _parse_fecha_iso(fecha_raw)
                    if fecha_date is None:
                        raise ValueError
                except Exception:
                    errores.append(f"Fila {i + 1}: fecha inválida (usa el selector).")
                    continue

                ok_fd, msg_fd = validar_fecha_operativa(fecha_date)
                if not ok_fd:
                    errores.append(f"Fila {i + 1}: {msg_fd or 'fecha no admisible.'}")
                    continue

                try:
                    cantidad_int = _safe_int(cantidad_raw)
                    if cantidad_int is None or cantidad_int <= 0:
                        raise ValueError
                except Exception:
                    errores.append(f"Fila {i + 1}: cantidad inválida.")
                    continue

                try:
                    peso_float = _safe_float(peso_raw)
                    if peso_float is None or peso_float <= 0:
                        raise ValueError
                except Exception:
                    errores.append(f"Fila {i + 1}: peso inválido.")
                    continue

                terminacion_repo.insert_terminacion_row(
                    conn,
                    fecha_date,
                    cantidad_int,
                    peso_float,
                    pistas_raw,
                    obs_raw if obs_raw != "" else None,
                )

                guardados += 1

    except Exception as e:
        return {
            "next": "agregar",
            "flashes": [(f"❌ Error al guardar en terminación: {e}", "danger")],
        }

    flashes: list[tuple[str, str]] = []

    if guardados > 0:
        msg = f"✅ Terminación: {guardados} registro(s) guardado(s)."
        if filas_vacias > 0:
            msg += f" Se ignoraron {filas_vacias} fila(s) vacía(s)."
        flashes.append((msg, "success"))
    else:
        flashes.append(
            ("⚠️ No se guardó nada (filas vacías o incompletas).", "warning")
        )

    if errores:
        preview = " | ".join(errores[:4])
        extra = "" if len(errores) <= 4 else f" ... (+{len(errores) - 4} más)"
        flashes.append(
            (f"⚠️ Se omitieron {len(errores)} fila(s): {preview}{extra}", "warning")
        )

    return {"next": "ver", "flashes": flashes}


def run_update_terminacion_post(
    terminacion_id: int,
    set_fragments: list[str],
    params: Sequence[Any],
) -> None:
    """Persiste UPDATE; relanza excepciones (la ruta devuelve 500 como antes)."""
    with db_conn() as conn:
        terminacion_repo.update_terminacion_columns(
            conn, set_fragments, tuple(params), terminacion_id
        )


def run_eliminar_terminacion(terminacion_id: int) -> dict[str, Any]:
    try:
        with db_conn() as conn:
            if not terminacion_repo.terminacion_exists_by_id(conn, terminacion_id):
                return {"result": "not_found"}
            terminacion_repo.delete_terminacion_by_id(conn, terminacion_id)
        return {"result": "deleted"}
    except Exception as e:
        return {"result": "error", "error": str(e)}


def run_ver_terminacion_context(pg_display: str) -> VerTerminacionContextResult:
    """
    Lee ``terminacion``, arma listado y gráficos para ``terminacion.html``.

    La ruta interpreta ``mode`` y aplica ``render_template`` o respuesta de error.
    """
    try:
        with db_conn() as conn:
            df = terminacion_repo.fetch_all_terminacion_df(conn)
    except Exception as e:
        return {
            "mode": "error_read",
            "body": (
                "❌ Error al conectar o leer la tabla terminacion en PostgreSQL.<br>"
                f"Detalle: <b>{str(e)}</b><br><br>"
                f"Conexión: <b>{pg_display}</b>"
            ),
            "status": 500,
        }

    if df.empty:
        return {"mode": "empty"}

    try:
        df_norm = dom_listado.prepare_terminacion_listado_dataframe(df)
        datos = dom_listado.build_terminacion_listado_datos(df_norm)
        grafico_cantidad, grafico_peso = charts_listado.build_graficos_terminacion_listado(
            df_norm
        )
        return {
            "mode": "ok",
            "datos": datos,
            "grafico_cantidad": grafico_cantidad,
            "grafico_peso": grafico_peso,
        }
    except Exception as e:
        return {
            "mode": "error_process",
            "body": (
                "❌ Error al procesar datos de terminación desde la base de datos:<br>"
                f"<b>{str(e)}</b><br><br>"
                f"Conexión: <b>{pg_display}</b>"
            ),
            "status": 500,
        }


def run_editar_terminacion_load(
    terminacion_id: int, pg_display: str
) -> EditarTerminacionLoadResult:
    """
    Lee un registro por id, normaliza columnas y arma ``evento`` para
    ``editar_terminacion.html``. Devuelve ``df`` normalizado para el POST.
    """
    try:
        with db_conn() as conn:
            df = terminacion_repo.fetch_terminacion_by_id(conn, terminacion_id)
        if df.empty:
            return {
                "mode": "not_found",
                "body": f"❌ Registro de terminación no encontrado (id={terminacion_id}).",
                "status": 404,
            }
        df = dom_editar.normalizar_columnas_terminacion_editar(df)
    except Exception as e:
        return {
            "mode": "error_read",
            "body": (
                "❌ Error al consultar terminación en PostgreSQL.<br>"
                f"Detalle: <b>{str(e)}</b><br><br>"
                f"Conexión: <b>{pg_display}</b>"
            ),
            "status": 500,
        }
    evento = dom_editar.build_evento_for_editar_template(df)
    return {"mode": "ok", "df": df, "evento": evento}


def run_estadisticas_terminacion_context() -> EstadisticasTerminacionContextResult:
    """
    Lee ``terminacion`` y ``objetivos``, arma series y gráficos para
    ``estadisticas_terminacion.html``.
    """
    try:
        with db_conn() as conn:
            df = terminacion_repo.fetch_all_terminacion_df(conn)
            objetivos = terminacion_repo.fetch_objetivos_df(conn)
    except Exception as e:
        return {
            "mode": "error",
            "body": f"No se pudo cargar desde la base de datos: {str(e)}",
            "status": 500,
        }

    prep = dom_estadisticas.prepare_estadisticas_terminacion_inputs(df, objetivos)
    if isinstance(prep, EstadisticasTerminacionPrepFail):
        return {"mode": "error", "body": prep.message, "status": prep.status}

    imgs = charts_estadisticas.build_imagenes_estadisticas_terminacion(prep)
    return {
        "mode": "ok",
        "img_cant_sem": imgs["img_cant_sem"],
        "img_cant_mes": imgs["img_cant_mes"],
        "img_peso_sem": imgs["img_peso_sem"],
        "img_peso_mes": imgs["img_peso_mes"],
    }
