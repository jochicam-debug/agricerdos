"""Dominio: movimientos manuales (ingresos/egresos), historial y PDF legacy."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping

import pandas as pd


def normalize_tipo_ie_filter(tipo: str) -> str:
    t = (tipo or "").strip().lower()
    if t == "gasto":
        return "egreso"
    return t


def resumen_movimientos_desde_df(df: pd.DataFrame) -> tuple[float, float, float]:
    if df.empty or "tipo" not in df.columns or "monto" not in df.columns:
        return 0.0, 0.0, 0.0
    ing = float(df.loc[df["tipo"] == "ingreso", "monto"].sum())
    egr = float(df.loc[df["tipo"] == "egreso", "monto"].sum())
    return ing, egr, ing - egr


@dataclass
class ParsedMovimiento:
    fecha: date
    tipo: str
    categoria: str
    descripcion: str
    monto: float


def parse_movimiento_form_standard(
    form: Mapping[str, Any],
    *,
    tipo_invalido_msg: str = "❌ El tipo debe ser 'ingreso' o 'egreso'.",
    fecha_invalida_msg: str = "❌ La fecha no tiene un formato válido.",
) -> tuple[ParsedMovimiento | None, str | None]:
    """
    Formulario estándar (ingresos_egresos / editar_ingreso_egreso): tipo ingreso|egreso.
    Devuelve (parsed, mensaje_error) o (None, mensaje).
    """
    fecha_str = (form.get("fecha") or "").strip()
    tipo = normalize_tipo_ie_filter((form.get("tipo") or "").strip().lower())
    categoria = (form.get("categoria") or "").strip()
    descripcion = (form.get("descripcion") or "").strip()
    monto_str = (form.get("monto") or "0").strip().replace(",", ".")

    if not fecha_str:
        return None, "❌ Debés ingresar una fecha."
    if tipo not in ("ingreso", "egreso"):
        return None, tipo_invalido_msg
    try:
        fecha_d = datetime.strptime(fecha_str, "%Y-%m-%d").date()
    except ValueError:
        return None, fecha_invalida_msg
    try:
        monto = float(monto_str)
    except ValueError:
        return None, "❌ El monto ingresado no es válido."

    return ParsedMovimiento(fecha_d, tipo, categoria, descripcion, monto), None


def parse_movimiento_form_legacy_tipo(form: Mapping[str, Any]) -> tuple[ParsedMovimiento | None, str | None]:
    """
    Plantilla legacy ``editar_movimiento.html``: tipo display Egreso|Ingreso.
    """
    fecha_str = (form.get("fecha") or "").strip()
    tipo_disp = (form.get("tipo") or "").strip()
    categoria = (form.get("categoria") or "").strip()
    descripcion = (form.get("descripcion") or "").strip()
    monto_str = (form.get("monto") or "0").strip().replace(",", ".")

    if not fecha_str:
        return None, "❌ Debés ingresar una fecha."
    tipo_db = "egreso" if tipo_disp == "Egreso" else "ingreso"
    try:
        fecha_d = datetime.strptime(fecha_str, "%Y-%m-%d").date()
    except ValueError:
        return None, "❌ Fecha inválida."
    try:
        monto = float(monto_str)
    except ValueError:
        return None, "❌ Monto inválido."

    return ParsedMovimiento(fecha_d, tipo_db, categoria, descripcion, monto), None


def legacy_mov_dict_from_ie_row(row: dict) -> dict:
    """Claves que espera ``editar_movimiento.html`` (contrato heredado)."""
    fecha_raw = row.get("fecha")
    if hasattr(fecha_raw, "strftime"):
        fecha_s = fecha_raw.strftime("%Y-%m-%d")
    elif fecha_raw:
        fecha_s = str(fecha_raw)[:10]
    else:
        fecha_s = ""
    tr = (row.get("tipo") or "").strip().lower()
    if tr in ("egreso", "gasto"):
        tipo_disp = "Egreso"
    else:
        tipo_disp = "Ingreso"
    raw_m = row.get("monto_")
    if raw_m is None:
        raw_m = row.get("monto")
    try:
        monto_f = float(raw_m)
    except (TypeError, ValueError):
        monto_f = 0.0
    return {
        "Fecha": fecha_s,
        "Tipo": tipo_disp,
        "Categoría": row.get("categoria") or "",
        "Descripción": row.get("descripcion") or "",
        "Monto ($)": monto_f,
    }


def registro_dict_for_editar_ie_template(row: dict) -> dict:
    """Normaliza fila BD para ``editar_ingreso_egreso.html``."""
    data = dict(row)
    t = (data.get("tipo") or "").strip().lower()
    if t in ("gasto", "egreso"):
        t = "egreso"
    elif t not in ("ingreso", "egreso"):
        t = "ingreso"
    data["tipo"] = t
    try:
        data["monto"] = float(data.get("monto_") if data.get("monto_") is not None else 0)
    except (TypeError, ValueError):
        data["monto"] = 0.0
    if data.get("fecha"):
        try:
            data["fecha"] = data["fecha"].strftime("%Y-%m-%d")
        except Exception:
            data["fecha"] = str(data["fecha"])[:10]
    return data


def legacy_pdf_dataframe_from_raw(raw: pd.DataFrame) -> pd.DataFrame:
    """
    A partir del SELECT explícito de movimientos, arma columnas del PDF legacy.
    """
    cols = ["Fecha", "Tipo", "Categoría", "Descripción", "Monto ($)"]
    if raw.empty:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame()
    out["Fecha"] = pd.to_datetime(raw["fecha"], errors="coerce")
    tl = raw["tipo"].astype(str).str.lower().str.strip()
    out["Tipo"] = "Ingreso"
    out.loc[tl.isin(["egreso", "gasto"]), "Tipo"] = "Egreso"
    out["Categoría"] = raw["categoria"].fillna("").astype(str)
    out["Descripción"] = raw["descripcion"].fillna("").astype(str)
    out["Monto ($)"] = pd.to_numeric(raw["monto"], errors="coerce").fillna(0.0)
    return out


def filter_legacy_pdf_dataframe(
    df: pd.DataFrame,
    *,
    tipo: str,
    descripcion: str,
    desde: str,
    hasta: str,
) -> pd.DataFrame:
    """Filtros del export PDF legacy (plantilla string en ``pdf_service``)."""
    if df.empty:
        return df
    df = df.copy()
    df.columns = df.columns.str.strip()
    df = df.fillna("")

    if "Fecha" in df.columns:
        df["Fecha"] = pd.to_datetime(df["Fecha"], errors="coerce")
        df = df.dropna(subset=["Fecha"])

    if tipo and "Tipo" in df.columns:
        df = df[df["Tipo"].astype(str).str.lower() == tipo.lower()]
    if descripcion and "Descripción" in df.columns:
        df = df[df["Descripción"].astype(str).str.lower().str.contains(descripcion)]
    if desde and "Fecha" in df.columns:
        df = df[df["Fecha"] >= pd.to_datetime(desde)]
    if hasta and "Fecha" in df.columns:
        df = df[df["Fecha"] <= pd.to_datetime(hasta)]

    return df.sort_values(by="Fecha", ascending=False)


def legacy_pdf_totals(df: pd.DataFrame) -> tuple[float, float, float]:
    col_monto = "Monto ($)"
    work = df.copy() if col_monto not in df.columns else df
    if col_monto not in df.columns:
        work[col_monto] = 0.0
    total_ingresos = work[work["Tipo"] == "Ingreso"][col_monto].astype(float).sum()
    total_egresos = work[work["Tipo"].isin(["Egreso", "Gasto"])][col_monto].astype(float).sum()
    return float(total_ingresos), float(total_egresos), float(total_ingresos - total_egresos)


def historial_aplicar_filtro_buscar(df: pd.DataFrame, buscar: str) -> pd.DataFrame:
    """Filtra filas cuya descripción o categoría contengan ``buscar`` (minúsculas)."""
    if df.empty or not (buscar or "").strip():
        return df
    b = buscar.strip().lower()
    mask = df["descripcion"].astype(str).str.lower().str.contains(b, na=False) | df[
        "categoria"
    ].astype(str).str.lower().str.contains(b, na=False)
    return df[mask].copy()


def historial_template_context(
    *,
    registros: list[dict[str, Any]],
    fecha_desde: str,
    fecha_hasta: str,
    tipo: str,
    buscar: str,
    total_ingresos: float,
    total_egresos: float,
    saldo: float,
) -> dict[str, Any]:
    return {
        "datos": registros,
        "fecha_desde": fecha_desde,
        "fecha_hasta": fecha_hasta,
        "tipo": tipo,
        "buscar": buscar,
        "total_ingresos": total_ingresos,
        "total_egresos": total_egresos,
        "saldo": saldo,
    }


def ingresos_egresos_template_context(
    *,
    registros: list[dict[str, Any]],
    tipo: str,
    fecha_desde: str,
    fecha_hasta: str,
    total_ingresos: float,
    total_egresos: float,
    saldo: float,
) -> dict[str, Any]:
    return {
        "datos": registros,
        "tipo": tipo,
        "fecha_desde": fecha_desde,
        "fecha_hasta": fecha_hasta,
        "total_ingresos": total_ingresos,
        "total_egresos": total_egresos,
        "saldo": saldo,
    }


def empty_ingresos_egresos_context(tipo: str, fecha_desde: str, fecha_hasta: str) -> dict[str, Any]:
    return ingresos_egresos_template_context(
        registros=[],
        tipo=tipo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        total_ingresos=0.0,
        total_egresos=0.0,
        saldo=0.0,
    )
