"""Dominio puro: ventas de animales (historial, resúmenes, validaciones, parseo formularios)."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping

TIPO_VENTA_LABEL = {
    "capones": "Capones",
    "madres_descarte": "Madres de descarte",
    "madre_reproductora": "Madre reproductora",
    "padrillo_reproductor": "Padrillo reproductor",
    "lechones": "Lechones",
}

HISTORIAL_ETIQUETAS_TIPO = {
    "capones": "Capón",
    "madres_descarte": "Cerda descarte",
    "madre_reproductora": "Cerda reproductora",
    "lechones": "Lechón",
    "padrillo_reproductor": "Padrillo",
}

VALID_TIPOS_ALTA = frozenset(
    {"capones", "madres_descarte", "madre_reproductora", "padrillo_reproductor", "lechones"}
)
VALID_TIPOS_EDIT = frozenset(
    {"capones", "madres_descarte", "madre_reproductora", "padrillo_reproductor", "lechones"}
)


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(str(value).replace(",", ".").strip()))
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or str(value).strip() == "":
            return default
        return float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return default


def promedio_simple(valores: list[Any], decimales: int = 2) -> float | None:
    nums = []
    for v in valores:
        try:
            if v is not None:
                nums.append(float(v))
        except (TypeError, ValueError):
            pass
    if not nums:
        return None
    return round(sum(nums) / len(nums), decimales)


def suma_o_none(valores: list[Any], decimales: int = 2) -> float | None:
    nums = []
    for v in valores:
        try:
            if v is not None:
                nums.append(float(v))
        except (TypeError, ValueError):
            pass
    if not nums:
        return None
    return round(sum(nums), decimales)


def enriquecer_fila_historial_capones(row: dict[str, Any] | None) -> None:
    if row is None:
        return

    def fnum(x: Any, default: float = 0.0) -> float:
        try:
            if x is None:
                return default
            return float(x)
        except (TypeError, ValueError):
            return default

    cant = int(fnum(row.get("cantidad")) or 0)
    pc_raw = row.get("peso_criadero")
    pt_raw = row.get("peso_total")
    if pc_raw is not None and fnum(pc_raw) > 0:
        peso_cr = round(fnum(pc_raw), 2)
    else:
        peso_cr = round(fnum(pt_raw), 2) if pt_raw is not None else 0.0

    pm = round(fnum(row.get("peso_frigorifico")), 2)
    pr = round(fnum(row.get("peso_res")), 2)
    pk = fnum(row.get("precio_kg"))

    row["peso_total_criadero_v"] = peso_cr

    pp = row.get("peso_promedio")
    pp_f = fnum(pp) if pp is not None else 0.0
    if cant > 0 and peso_cr > 0:
        row["peso_promedio_criadero_v"] = round(peso_cr / cant, 3)
    elif pp_f > 0:
        row["peso_promedio_criadero_v"] = round(pp_f, 3)
    else:
        row["peso_promedio_criadero_v"] = None

    if cant > 0 and pm > 0:
        row["peso_promedio_matadero_v"] = round(pm / cant, 3)
    else:
        row["peso_promedio_matadero_v"] = None

    if row.get("diferencia_peso") is None and peso_cr > 0 and pm > 0:
        row["diferencia_peso"] = round(peso_cr - pm, 2)

    dk = row.get("diferencia_peso")
    if dk is not None and peso_cr > 0:
        try:
            row["diferencia_pct_v"] = round((float(dk) / peso_cr) * 100.0, 2)
        except (TypeError, ValueError, ZeroDivisionError):
            row["diferencia_pct_v"] = None
    else:
        row["diferencia_pct_v"] = None

    precio = row.get("precio")
    precio_f = fnum(precio) if precio is not None else 0.0
    if (precio is None or precio_f <= 0) and pm > 0 and pk >= 0:
        precio_f = round(pm * pk, 2)
        row["precio"] = precio_f

    iva_raw = row.get("iva")
    iva_pct = fnum(iva_raw) if iva_raw is not None else 0.0

    ptot = row.get("precio_total")
    tot_f = fnum(ptot) if ptot is not None else 0.0
    if (ptot is None or tot_f <= 0) and precio_f > 0:
        iva_monto = round(precio_f * (iva_pct / 100.0), 2) if iva_pct > 0 else 0.0
        row["precio_total"] = round(precio_f + iva_monto, 2)

    tot_f2 = fnum(row.get("precio_total"))
    if cant > 0 and tot_f2 > 0:
        row["precio_prom_venta_v"] = round(tot_f2 / cant, 2)
    else:
        row["precio_prom_venta_v"] = None

    rr = row.get("rinde")
    r_f = fnum(rr) if rr is not None else 0.0
    if (rr is None or r_f <= 0) and pr > 0 and pm > 0:
        row["rinde"] = round((pr / pm) * 100.0, 2)

    rinde_now = fnum(row.get("rinde")) if row.get("rinde") is not None else 0.0
    pe = row.get("peso_en_pie")
    if (pe is None or fnum(pe) <= 0) and pr > 0 and rinde_now > 0 and rinde_now <= 100:
        row["peso_en_pie"] = round(pr / (rinde_now / 100.0), 2)


def construir_resumen(
    periodo_rows: list[dict[str, Any]],
    tipo_resumen: str,
    fecha_corte: date | None,
    *,
    tipo_venta: str | None = None,
) -> dict[str, Any] | None:
    if not periodo_rows or fecha_corte is None:
        return None

    fechas_validas: list[date] = []
    for r in periodo_rows:
        f = r.get("fecha_date")
        if isinstance(f, date):
            fechas_validas.append(f)

    if not fechas_validas:
        return None

    fecha_ref = max(fechas_validas)
    iso_year, iso_week, _ = fecha_ref.isocalendar()

    cantidad_total = sum(int(r.get("cantidad") or 0) for r in periodo_rows)
    peso_total_sum = round(
        sum(
            float(
                r.get("peso_total_criadero_v")
                if r.get("peso_total_criadero_v") is not None
                else (r.get("peso_total") or 0)
            )
            for r in periodo_rows
        ),
        2,
    )
    precio_total_sum = round(sum(float(r.get("precio_total") or 0) for r in periodo_rows), 2)

    peso_criadero_sum = suma_o_none([r.get("peso_criadero") for r in periodo_rows], 2)
    peso_frigorifico_sum = suma_o_none([r.get("peso_frigorifico") for r in periodo_rows], 2)
    peso_res_sum = suma_o_none([r.get("peso_res") for r in periodo_rows], 2)
    peso_en_pie_sum = suma_o_none([r.get("peso_en_pie") for r in periodo_rows], 2)

    pf_sum_n = float(peso_frigorifico_sum) if peso_frigorifico_sum is not None else None
    if pf_sum_n is not None and peso_total_sum > 0:
        dk_periodo = round(peso_total_sum - pf_sum_n, 2)
        dif_pct_periodo = round((dk_periodo / peso_total_sum) * 100.0, 2)
    else:
        dk_periodo = None
        dif_pct_periodo = None

    peso_prom_criadero_avg = promedio_simple([r.get("peso_promedio_criadero_v") for r in periodo_rows], 3)
    if peso_prom_criadero_avg is None:
        peso_prom_criadero_avg = promedio_simple([r.get("peso_promedio") for r in periodo_rows], 3)
    peso_prom_matadero_avg = promedio_simple([r.get("peso_promedio_matadero_v") for r in periodo_rows], 3)
    peso_promedio_avg = peso_prom_criadero_avg
    precio_kg_avg = promedio_simple([r.get("precio_kg") for r in periodo_rows], 2)
    diferencia_avg = promedio_simple([r.get("diferencia_peso") for r in periodo_rows], 2)
    rinde_avg = promedio_simple([r.get("rinde") for r in periodo_rows], 2)

    tipo_label = TIPO_VENTA_LABEL.get(tipo_venta or "capones", tipo_venta or "Capones")

    resumen: dict[str, Any] = {
        "tipo_fila": tipo_resumen,
        "fecha": fecha_corte.isoformat() if isinstance(fecha_corte, date) else "",
        "cantidad": cantidad_total,
        "peso_total": peso_total_sum,
        "peso_promedio": peso_promedio_avg if peso_promedio_avg is not None else 0,
        "peso_promedio_matadero": peso_prom_matadero_avg if peso_prom_matadero_avg is not None else 0,
        "precio_kg": precio_kg_avg if precio_kg_avg is not None else 0,
        "precio_total": precio_total_sum,
        "peso_criadero": peso_criadero_sum,
        "peso_frigorifico": peso_frigorifico_sum,
        "diferencia_peso": diferencia_avg,
        "diferencia_kg_periodo": dk_periodo,
        "diferencia_pct_periodo": dif_pct_periodo,
        "peso_res": peso_res_sum,
        "rinde": rinde_avg,
        "peso_en_pie": peso_en_pie_sum,
        "observaciones": "",
    }

    if tipo_resumen == "resumen_semanal":
        resumen["semana_iso"] = f"{iso_year}-W{iso_week:02d}"
        resumen["titulo"] = f"Resumen semana {iso_week} - {iso_year}" + (f" - {tipo_label}" if tipo_venta else "")
    elif tipo_resumen == "resumen_mensual":
        resumen["periodo_mes"] = fecha_ref.strftime("%Y-%m")
        resumen["titulo"] = f"Resumen mes {fecha_ref.strftime('%Y-%m')}" + (f" - {tipo_label}" if tipo_venta else "")
    elif tipo_resumen == "resumen_anual":
        resumen["periodo_anio"] = str(fecha_ref.year)
        resumen["titulo"] = f"Resumen año {fecha_ref.year}" + (f" - {tipo_label}" if tipo_venta else "")

    return resumen


def build_historial_where(args: Mapping[str, Any]) -> tuple[str, list[Any], str, bool, int]:
    hist_fecha_desde = (args.get("hist_fecha_desde") or "").strip()
    hist_fecha_hasta = (args.get("hist_fecha_hasta") or "").strip()
    hist_cliente = (args.get("hist_cliente") or "").strip()
    hist_factura = (args.get("hist_factura") or "").strip()
    hist_remito = (args.get("hist_remito") or "").strip()
    hist_tipo = (args.get("hist_tipo") or "capones").strip().lower()

    hist_where: list[str] = []
    hist_params: list[Any] = []

    if hist_tipo == "todos":
        pass
    elif hist_tipo == "cerdas":
        hist_where.append(
            "LOWER(TRIM(COALESCE(tipo_venta, ''))) IN ('madres_descarte', 'madre_reproductora')"
        )
    elif hist_tipo == "capones":
        hist_where.append("LOWER(TRIM(COALESCE(tipo_venta, ''))) IN ('', 'capones')")
    elif hist_tipo in (
        "madres_descarte",
        "madre_reproductora",
        "lechones",
        "padrillo_reproductor",
    ):
        hist_where.append("LOWER(TRIM(COALESCE(tipo_venta, ''))) = %s")
        hist_params.append(hist_tipo)
    else:
        hist_tipo = "capones"
        hist_where.append("LOWER(TRIM(COALESCE(tipo_venta, ''))) IN ('', 'capones')")

    if hist_fecha_desde:
        hist_where.append("fecha >= %s")
        hist_params.append(hist_fecha_desde)
    if hist_fecha_hasta:
        hist_where.append("fecha <= %s")
        hist_params.append(hist_fecha_hasta)
    if hist_cliente:
        hist_where.append("COALESCE(cliente, '') ILIKE %s")
        hist_params.append(f"%{hist_cliente}%")
    if hist_factura:
        hist_where.append("COALESCE(TRIM(CAST(numero_factura AS TEXT)), '') ILIKE %s")
        hist_params.append(f"%{hist_factura}%")
    if hist_remito:
        hist_where.append("COALESCE(TRIM(CAST(remito AS TEXT)), '') ILIKE %s")
        hist_params.append(f"%{hist_remito}%")

    hist_where_sql = " AND ".join(hist_where) if hist_where else "TRUE"
    hist_tiene_filtros = bool(
        hist_fecha_desde
        or hist_fecha_hasta
        or hist_cliente
        or hist_factura
        or hist_remito
        or hist_tipo != "capones"
    )
    hist_limit = 800 if hist_tiene_filtros else 200
    return hist_where_sql, hist_params, hist_tipo, hist_tiene_filtros, hist_limit


def annotate_venta_rows_for_historial(ventas_rows: list[dict[str, Any]]) -> None:
    for r in ventas_rows:
        fecha_row = r.get("fecha")
        fecha_date: date | None = None
        if isinstance(fecha_row, date):
            fecha_date = fecha_row
            fecha_texto = fecha_row.isoformat()
        else:
            fecha_texto = str(fecha_row) if fecha_row else ""
            try:
                fecha_date = datetime.strptime(fecha_texto[:10], "%Y-%m-%d").date()
            except ValueError:
                fecha_date = None
        r["fecha"] = fecha_texto
        r["fecha_date"] = fecha_date
        r["tipo_fila"] = "venta"


def build_mixed_historial_rows(ventas_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    filas_historial: list[dict[str, Any]] = []
    if not ventas_rows:
        return filas_historial

    annotate_venta_rows_for_historial(ventas_rows)

    mensual_acum: list[dict[str, Any]] = []
    anual_acum: list[dict[str, Any]] = []
    total_rows = len(ventas_rows)

    for idx, row in enumerate(ventas_rows):
        filas_historial.append(row)
        fecha_actual = row.get("fecha_date")
        mensual_acum.append(row)
        anual_acum.append(row)

        siguiente_fecha = None
        if idx + 1 < total_rows:
            siguiente_fecha = ventas_rows[idx + 1].get("fecha_date")

        cierra_mes = False
        cierra_anio = False
        if fecha_actual is not None:
            if siguiente_fecha is None:
                cierra_mes = True
                cierra_anio = True
            else:
                if (fecha_actual.year, fecha_actual.month) != (siguiente_fecha.year, siguiente_fecha.month):
                    cierra_mes = True
                if fecha_actual.year != siguiente_fecha.year:
                    cierra_anio = True

        if cierra_mes:
            mensual_por_tipo: dict[str, list] = {}
            for r in mensual_acum:
                t = (r.get("tipo_venta") or "capones").strip().lower()
                mensual_por_tipo.setdefault(t, []).append(r)
            for tipo, filas_tipo in sorted(mensual_por_tipo.items()):
                rm = construir_resumen(filas_tipo, "resumen_mensual", fecha_actual, tipo_venta=tipo)
                if rm:
                    filas_historial.append(rm)
            mensual_acum = []

        if cierra_anio:
            anual_por_tipo: dict[str, list] = {}
            for r in anual_acum:
                t = (r.get("tipo_venta") or "capones").strip().lower()
                anual_por_tipo.setdefault(t, []).append(r)
            for tipo, filas_tipo in sorted(anual_por_tipo.items()):
                ra = construir_resumen(filas_tipo, "resumen_anual", fecha_actual, tipo_venta=tipo)
                if ra:
                    filas_historial.append(ra)
            anual_acum = []

    return filas_historial


def compute_sumatoria_mensual(filas_historial: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float]:
    sumatoria_mensual: list[dict[str, Any]] = []
    total_facturacion_historial = 0.0
    for row in filas_historial:
        if row.get("tipo_fila") == "resumen_mensual":
            pm = row.get("periodo_mes") or ""
            pt = float(row.get("precio_total") or 0)
            total_facturacion_historial += pt
            existing = next((x for x in sumatoria_mensual if x.get("periodo_mes") == pm), None)
            if existing:
                existing["facturacion"] = round(existing["facturacion"] + pt, 2)
            else:
                sumatoria_mensual.append({"periodo_mes": pm, "facturacion": round(pt, 2)})
    sumatoria_mensual.sort(key=lambda x: x["periodo_mes"] or "", reverse=True)
    return sumatoria_mensual, total_facturacion_historial


def normalize_resumen_clientes_rows(raw_rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in raw_rows:
        cant = float(r.get("cantidad") or 0)
        pc = float(r.get("peso_total_criadero") or 0)
        pm = float(r.get("peso_total_matadero") or 0)
        prec = float(r.get("precio") or 0)
        prec_iva = float(r.get("precio_total") or 0)
        dif_kg = round(pc - pm, 2)
        dif_pct = round((dif_kg / pc) * 100.0, 2) if pc > 0 else 0.0
        out.append(
            {
                "cliente": r.get("cliente") or "Sin nombre",
                "cantidad": int(cant),
                "peso_total_criadero": round(pc, 2),
                "peso_total_matadero": round(pm, 2),
                "diferencia_kg": dif_kg,
                "diferencia_pct": dif_pct,
                "peso_prom_criadero": round(pc / cant, 2) if cant > 0 else 0.0,
                "peso_prom_matadero": round(pm / cant, 2) if cant > 0 else 0.0,
                "precio": round(prec, 2),
                "precio_total": round(prec_iva, 2),
                "precio_prom_venta": round(prec_iva / cant, 2) if cant > 0 else 0.0,
            }
        )
    return out


def month_bounds(hoy: date) -> tuple[date, date]:
    inicio_mes = hoy.replace(day=1)
    if hoy.month == 12:
        inicio_sig = date(hoy.year + 1, 1, 1)
    else:
        inicio_sig = date(hoy.year, hoy.month + 1, 1)
    return inicio_mes, inicio_sig


@dataclass
class VentaAnimalAltaParsed:
    fecha: str
    tipo_venta: str
    cliente: str
    cantidad: int
    peso_total: float
    precio_kg: float
    precio_form: float
    iva: float
    numero_factura: str | None
    remito: str | None
    observaciones: str
    peso_criadero: float
    peso_frigorifico: float
    peso_res: float
    rinde_form: float


def parse_venta_animal_alta_form(form: Mapping[str, Any]) -> VentaAnimalAltaParsed:
    return VentaAnimalAltaParsed(
        fecha=(form.get("fecha") or "").strip(),
        tipo_venta=(form.get("tipo_venta") or "capones").strip().lower(),
        cliente=(form.get("cliente") or "").strip(),
        cantidad=safe_int(form.get("cantidad"), 0),
        peso_total=safe_float(form.get("peso_total"), 0.0),
        precio_kg=safe_float(form.get("precio_kg"), 0.0),
        precio_form=safe_float(form.get("precio"), 0.0),
        iva=safe_float(form.get("iva"), 0.0),
        numero_factura=(form.get("numero_factura") or "").strip() or None,
        remito=(form.get("remito") or "").strip() or None,
        observaciones=(form.get("observaciones") or "").strip(),
        peso_criadero=safe_float(form.get("peso_criadero"), 0.0),
        peso_frigorifico=safe_float(form.get("peso_frigorifico"), 0.0),
        peso_res=safe_float(form.get("peso_res"), 0.0),
        rinde_form=safe_float(form.get("rinde"), 0.0),
    )


def validate_venta_animal_alta(p: VentaAnimalAltaParsed) -> list[tuple[str, str]]:
    """Lista de (mensaje, categoría flash). Vacía si OK."""
    errs: list[tuple[str, str]] = []
    if not p.fecha:
        errs.append(("❌ Debes indicar la fecha.", "danger"))
        return errs
    try:
        datetime.strptime(p.fecha, "%Y-%m-%d")
    except ValueError:
        errs.append(("❌ La fecha no es válida.", "danger"))
        return errs
    if p.tipo_venta not in VALID_TIPOS_ALTA:
        errs.append(("❌ Tipo de venta inválido.", "danger"))
    if not p.cliente:
        errs.append(("❌ Debes indicar el cliente.", "danger"))
    if p.cantidad < 0:
        errs.append(("❌ La cantidad no puede ser negativa.", "danger"))
    if p.peso_total < 0:
        errs.append(("❌ El peso total no puede ser negativo.", "danger"))
    if p.precio_kg < 0 or p.precio_form < 0 or p.iva < 0:
        errs.append(("❌ Los precios no pueden ser negativos.", "danger"))
    pr, pf = p.peso_res, p.peso_frigorifico
    if pr > 0 and pf > 0 and pr > pf:
        errs.append(("❌ El peso res no puede ser mayor que el peso en frigorífico.", "danger"))
    if pr > 0 and pf > 0:
        rinde_chk = round((pr / pf) * 100, 2)
    elif p.rinde_form > 0:
        rinde_chk = round(p.rinde_form, 2)
    else:
        rinde_chk = 0.0
    if rinde_chk > 100:
        errs.append(("❌ El rinde no puede ser mayor al 100%.", "danger"))
    return errs


def compute_venta_animal_alta_db_values(
    p: VentaAnimalAltaParsed, fecha_db: date, calcular_peso_en_pie_fn: Any
) -> dict[str, Any]:
    pr, pf = p.peso_res, p.peso_frigorifico
    iva_pct = p.iva
    precio = p.precio_form
    if pf > 0 and p.precio_kg >= 0:
        precio = round(pf * p.precio_kg, 2)
    iva_monto = round(precio * (iva_pct / 100.0), 2) if iva_pct > 0 and precio > 0 else 0.0
    precio_total = round(precio + iva_monto, 2)
    peso_promedio = (
        round(p.peso_total / p.cantidad, 3) if p.cantidad > 0 and p.peso_total > 0 else (0.0 if p.cantidad > 0 else None)
    )
    if pr > 0 and pf > 0:
        rinde_val = round((pr / pf) * 100, 2)
    elif p.rinde_form > 0:
        rinde_val = round(p.rinde_form, 2)
    else:
        rinde_val = 0.0
    peso_en_pie = None
    if pr > 0 and rinde_val > 0:
        try:
            peso_en_pie = calcular_peso_en_pie_fn(pr, rinde_val, modo_estricto=False)
        except ValueError:
            peso_en_pie = None
    return {
        "fecha_db": fecha_db,
        "tipo_venta": p.tipo_venta,
        "cliente": p.cliente,
        "cantidad": p.cantidad if p.cantidad > 0 else None,
        "peso_total": p.peso_total if p.peso_total > 0 else None,
        "peso_promedio": peso_promedio,
        "precio_kg": p.precio_kg if p.precio_kg >= 0 else None,
        "precio": precio if precio > 0 else None,
        "iva": iva_pct if iva_pct > 0 else None,
        "precio_total": precio_total if precio_total > 0 else None,
        "numero_factura": p.numero_factura,
        "remito": p.remito,
        "observaciones": p.observaciones or None,
        "peso_criadero": p.peso_criadero if p.peso_criadero > 0 else None,
        "peso_frigorifico": pf if pf > 0 else None,
        "peso_res": pr if pr > 0 else None,
        "rinde_val": rinde_val if rinde_val > 0 else None,
        "peso_en_pie": peso_en_pie,
        "precio_total_ie": precio_total,
    }


def venta_row_to_edit_template_dict(row: Mapping[str, Any]) -> dict[str, Any]:
    fecha_str = row.get("fecha")
    if isinstance(fecha_str, date):
        fecha_str = fecha_str.isoformat()
    else:
        fecha_str = str(fecha_str or "")[:10]
    return {
        "id": row["id"],
        "fecha": fecha_str,
        "tipo_venta": row.get("tipo_venta") or "capones",
        "cliente": row.get("cliente") or "",
        "cantidad": row.get("cantidad") or 0,
        "peso_total": row.get("peso_total") or 0,
        "peso_promedio": row.get("peso_promedio") or 0,
        "precio_kg": row.get("precio_kg") or 0,
        "precio": row.get("precio") or 0,
        "iva": row.get("iva") if row.get("iva") is not None else 0,
        "precio_total": row.get("precio_total") or 0,
        "numero_factura": row.get("numero_factura") or "",
        "remito": row.get("remito") or "",
        "observaciones": row.get("observaciones") or "",
        "peso_criadero": row.get("peso_criadero") or "",
        "peso_frigorifico": row.get("peso_frigorifico") or row.get("peso_matadero") or "",
        "peso_res": row.get("peso_res") or "",
        "rinde": row.get("rinde") or "",
        "peso_en_pie": row.get("peso_en_pie") or "",
    }


def validate_and_compute_venta_animal_update(
    form: Mapping[str, Any],
    venta_id: int,
    calcular_peso_en_pie_fn: Any,
) -> tuple[list[tuple[str, str]], dict[str, Any] | None]:
    """Retorna (flashes_error, update_values) — update_values None si hay error de validación."""
    fecha = (form.get("fecha") or "").strip()
    tipo_venta = (form.get("tipo_venta") or "capones").strip().lower()
    cliente = (form.get("cliente") or "").strip()
    cantidad = safe_int(form.get("cantidad"), 0)
    peso_total = safe_float(form.get("peso_total"), 0.0)
    precio_kg = safe_float(form.get("precio_kg"), 0.0)
    precio_form = safe_float(form.get("precio"), 0.0)
    precio = precio_form
    iva = safe_float(form.get("iva"), 0.0)
    numero_factura = (form.get("numero_factura") or "").strip() or None
    remito = (form.get("remito") or "").strip() or None
    observaciones = (form.get("observaciones") or "").strip()
    peso_criadero = safe_float(form.get("peso_criadero"), 0.0)
    peso_frigorifico = safe_float(form.get("peso_frigorifico"), 0.0)
    peso_res = safe_float(form.get("peso_res"), 0.0)
    rinde_form = safe_float(form.get("rinde"), 0.0)

    errs: list[tuple[str, str]] = []
    if not fecha or not cliente:
        errs.append(("❌ Fecha y cliente son obligatorios.", "danger"))
        return errs, None
    try:
        fecha_db = datetime.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        errs.append(("❌ Fecha inválida.", "danger"))
        return errs, None

    tipo_venta = tipo_venta if tipo_venta in VALID_TIPOS_EDIT else "capones"
    pr, pf = peso_res, peso_frigorifico
    iva_pct = iva
    if pf > 0 and precio_kg >= 0:
        precio = round(pf * precio_kg, 2)
    iva_monto = round(precio * (iva_pct / 100.0), 2) if iva_pct > 0 and precio > 0 else 0.0
    precio_total = round(precio + iva_monto, 2)

    if pr > 0 and pf > 0:
        rinde_val = round((pr / pf) * 100, 2)
    elif rinde_form > 0:
        rinde_val = round(rinde_form, 2)
    else:
        rinde_val = 0.0

    if pr > 0 and pf > 0 and pr > pf:
        errs.append(("❌ El peso res no puede ser mayor que el peso en frigorífico.", "danger"))
    if rinde_val > 100:
        errs.append(("❌ El rinde no puede ser mayor al 100%.", "danger"))
    if errs:
        return errs, None

    peso_promedio = (
        round(peso_total / cantidad, 3) if cantidad > 0 and peso_total > 0 else (0.0 if cantidad > 0 else None)
    )
    peso_en_pie = None
    if pr > 0 and rinde_val > 0:
        try:
            peso_en_pie = calcular_peso_en_pie_fn(pr, rinde_val, modo_estricto=False)
        except ValueError:
            peso_en_pie = None
    return [], {
        "venta_id": venta_id,
        "fecha_db": fecha_db,
        "tipo_venta": tipo_venta,
        "cliente": cliente,
        "cantidad": cantidad if cantidad > 0 else None,
        "peso_total": peso_total if peso_total > 0 else None,
        "peso_promedio": peso_promedio,
        "precio_kg": precio_kg if precio_kg >= 0 else None,
        "precio": precio if precio > 0 else None,
        "iva": iva if iva > 0 else None,
        "precio_total": precio_total if precio_total > 0 else None,
        "numero_factura": numero_factura,
        "remito": remito,
        "observaciones": observaciones or None,
        "peso_criadero": peso_criadero if peso_criadero > 0 else None,
        "peso_frigorifico": pf if pf > 0 else None,
        "peso_res": pr if pr > 0 else None,
        "rinde_val": rinde_val if rinde_val > 0 else None,
        "peso_en_pie": peso_en_pie,
    }


def _norm_token(s: str) -> str:
    s = (s or "").strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"\W+", " ", s).strip()


def canon_metrica_estadisticas(m_raw: str) -> str:
    t = _norm_token(m_raw)
    mapping = {
        "cantidad": "cantidad",
        "cantidad vendida": "cantidad",
        "animales vendidos": "cantidad",
        "peso total": "peso_total",
        "peso_total": "peso_total",
        "peso promedio": "peso_promedio",
        "peso prom": "peso_promedio",
        "peso_promedio": "peso_promedio",
        "precio kg": "precio_kg",
        "precio por kg": "precio_kg",
        "precio/kg": "precio_kg",
        "precio_kg": "precio_kg",
        "peso res": "peso_res",
        "peso_res": "peso_res",
        "rinde": "rinde",
        "rendimiento": "rinde",
    }
    return mapping.get(t, t)
