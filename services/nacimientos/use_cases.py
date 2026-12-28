"""
Orquestación del dominio nacimientos (casos de uso).

Validación, normalización, pandas y llamadas al repositorio; ``commit``/``rollback`` aquí
cuando la operación sea transaccional (igual que ``services.inseminacion.use_cases``).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Mapping, Optional

import pandas as pd

from repositories import nacimientos_repository as repo
from services.nacimientos.domain import (
    NacimientosPageResult,
    build_nacimientos_page_context,
    records_to_nacimientos_df,
)
from services.nacimientos.domain_charts_dinamicas import (
    estadisticas_nacimientos_dinamicas_template_kwargs,
)
from services.nacimientos.domain_charts_estaticas import estadisticas_nacimientos_template_kwargs
from services.nacimientos.domain_informe_pdf import build_informe_pdf_template_context_from_df
from services.nacimientos import ia_omitida as ia_om
from services.nacimientos_intervalo import validar_intervalo_nuevo_parto
from repositories import inseminacion_repository as ins_repo
from utils.repro_normalization import get_inseminacion_table_name, normalizar_madre_key
from utils.repro_validation import (
    mensajes_validacion_inseminacion,
    validar_balance_camada,
    validar_fecha_operativa,
)


def run_build_nacimientos_page(
    conn,
    request_args: Mapping[str, Any],
    db_path_display: str,
    perfil_granja: Any,
    parametros_json_path: str,
) -> NacimientosPageResult:
    rows = repo.fetch_all_nacimientos_as_dicts(conn)
    df0 = records_to_nacimientos_df(rows)
    tabla_ia = get_inseminacion_table_name(conn)
    if tabla_ia:
        ins_rows = repo.fetch_inseminacion_padrillo_rows(conn, tabla_ia)
        ins_df = pd.DataFrame(ins_rows) if ins_rows else None
    else:
        ins_df = None
    if ins_df is not None and ins_df.empty:
        ins_df = None
    return build_nacimientos_page_context(
        df_nacimientos=df0,
        ins_df=ins_df,
        request_args=request_args,
        db_path_display=db_path_display,
        perfil_granja=perfil_granja,
        parametros_json_path=parametros_json_path,
    )


def _safe_int(value, default=0):
    try:
        if value is None:
            return default
        s = str(value).strip()
        if s == "":
            return default
        return int(float(s.replace(",", ".")))
    except (ValueError, TypeError):
        return default


def _safe_float(value, default=0.0):
    try:
        if value is None:
            return default
        s = str(value).strip()
        if s == "":
            return default
        return float(s.replace(",", "."))
    except (ValueError, TypeError):
        return default


def _pad(lst, size):
    lst = list(lst or [])
    while len(lst) < size:
        lst.append("")
    return lst


def _parse_fecha(fecha_str: str):
    s = (fecha_str or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            pass
    return None


def _row_has_any(*vals):
    for v in vals:
        if v is None:
            continue
        if isinstance(v, (int, float)) and v != 0:
            return True
        s = str(v).strip()
        if s != "":
            return True
    return False


def _padrillo_auto_desde_ins_df(madre, fecha_nacimiento, ins_df: pd.DataFrame) -> str:
    if ins_df is None or ins_df.empty:
        return ""
    try:
        df_ins = ins_df.copy()
        df_ins.columns = (
            df_ins.columns.str.strip().str.lower().str.replace(" ", "_")
        )
        if "fecha" not in df_ins.columns or "madre" not in df_ins.columns:
            return ""
        df_ins = df_ins[df_ins["fecha"].notna() & df_ins["madre"].notna()].copy()
        df_ins["fecha"] = pd.to_datetime(df_ins["fecha"], errors="coerce")
        df_ins = df_ins[df_ins["fecha"].notna()].copy()
        mk = normalizar_madre_key(madre)
        if not mk:
            return ""
        df_ins["madre_key"] = df_ins["madre"].map(normalizar_madre_key)
        posibles = df_ins[df_ins["madre_key"] == mk].copy()
        if posibles.empty:
            return ""
        posibles["dias_dif"] = (pd.Timestamp(fecha_nacimiento) - posibles["fecha"]).dt.days
        posibles = posibles[(posibles["dias_dif"] >= 112) & (posibles["dias_dif"] <= 116)]
        if posibles.empty:
            return ""
        posibles = posibles.sort_values("fecha", ascending=False)
        return str(posibles.iloc[0].get("padrillo", "") or "")
    except Exception:
        return ""


def _inseminacion_insert_meta(conn, tabla_ia: str) -> tuple[set[str], bool, str]:
    """Columnas IA, si llego_a_parto es numérico, y nombre de PK."""
    cols = ia_om.list_column_names(conn, tabla_ia)
    numeric_llego = False
    try:
        for col_name, data_type in ins_repo.fetch_inseminacion_columns_metadata(conn):
            if col_name.lower() == "llego_a_parto" and data_type in (
                "real",
                "double precision",
                "integer",
                "numeric",
                "smallint",
            ):
                numeric_llego = True
    except Exception:
        pass
    pk = "id" if "id" in cols else "id"
    return cols, numeric_llego, pk


def run_nacimientos_nuevo_post(
    conn, form_lists: dict[str, list], form_flat: Optional[Mapping[str, Any]] = None
) -> dict[str, Any]:
    """
    form_lists: claves fecha[], madre[], etc. como en request.form.getlist.
    Retorno: {"kind": "redirect_list", "flashes": [(msg, cat), ...]}
            o {"kind": "redirect_nuevo", "flashes": [...]}
    """
    flashes: list[tuple[str, str]] = []
    fechas = form_lists.get("fecha[]") or []
    madres = form_lists.get("madre[]") or []
    padrillos = form_lists.get("padrillo[]") or []
    nacidos_vivos_list = form_lists.get("nacidos_vivos[]") or []
    destetados_list = form_lists.get("destetados[]") or []
    peso_camada_list = form_lists.get("peso_camada[]") or []
    momias_list = form_lists.get("momias[]") or []
    nacidos_muertos_list = form_lists.get("nacidos_muertos[]") or []
    observaciones_list = form_lists.get("observaciones[]") or []
    ced_list = form_lists.get("ced[]") or []
    rec_list = form_lists.get("rec[]") or []
    muertos_postparto_list = form_lists.get("muertos_postparto[]") or []
    ced_post_parto_list = form_lists.get("ced_post_parto[]") or []

    n = min(
        10,
        max(
            len(fechas),
            len(madres),
            len(padrillos),
            len(nacidos_vivos_list),
            len(destetados_list),
            len(peso_camada_list),
            len(momias_list),
            len(nacidos_muertos_list),
            len(observaciones_list),
            len(ced_list),
            len(rec_list),
            len(muertos_postparto_list),
            len(ced_post_parto_list),
            0,
        ),
    )

    if n <= 0:
        flashes.append(("⚠️ No llegaron datos del formulario.", "warning"))
        return {"kind": "redirect_nuevo", "flashes": flashes}

    fechas = _pad(fechas, n)
    madres = _pad(madres, n)
    padrillos = _pad(padrillos, n)
    nacidos_vivos_list = _pad(nacidos_vivos_list, n)
    destetados_list = _pad(destetados_list, n)
    peso_camada_list = _pad(peso_camada_list, n)
    momias_list = _pad(momias_list, n)
    nacidos_muertos_list = _pad(nacidos_muertos_list, n)
    observaciones_list = _pad(observaciones_list, n)
    ced_list = _pad(ced_list, n)
    rec_list = _pad(rec_list, n)
    muertos_postparto_list = _pad(muertos_postparto_list, n)
    ced_post_parto_list = _pad(ced_post_parto_list, n)

    cur = None
    try:
        cur = conn.cursor()
        cols = repo.list_table_column_names(conn, "nacimientos")

        tabla_ia = get_inseminacion_table_name(conn)
        ins_df = (
            pd.DataFrame(repo.fetch_inseminacion_padrillo_rows(conn, tabla_ia))
            if tabla_ia
            else pd.DataFrame()
        )

        parsed_batch: list[dict[str, Any]] = []
        errores: list[str] = []
        omitidos = 0

        for i in range(n):
            fecha_str = (fechas[i] or "").strip()
            madre = (madres[i] or "").strip()
            padrillo_manual = (padrillos[i] or "").strip()
            nv_raw = (nacidos_vivos_list[i] or "").strip()
            dest_raw = (destetados_list[i] or "").strip()
            peso_raw = (peso_camada_list[i] or "").strip()
            mom_raw = (momias_list[i] or "").strip()
            nm_raw = (nacidos_muertos_list[i] or "").strip()
            obs = (observaciones_list[i] or "").strip()
            ced_raw = (ced_list[i] or "").strip()
            rec_raw = (rec_list[i] or "").strip()
            mpp_raw = (muertos_postparto_list[i] or "").strip()
            cpp_raw = (ced_post_parto_list[i] or "").strip()

            if not _row_has_any(
                fecha_str,
                madre,
                padrillo_manual,
                nv_raw,
                dest_raw,
                peso_raw,
                mom_raw,
                nm_raw,
                obs,
                ced_raw,
                rec_raw,
                mpp_raw,
                cpp_raw,
            ):
                omitidos += 1
                continue

            if not (fecha_str and madre and nv_raw != ""):
                omitidos += 1
                errores.append(
                    f"Fila {i + 1}: incompleta (requiere Fecha, Madre y Nacidos Vivos)."
                )
                continue

            fecha = _parse_fecha(fecha_str)
            if not fecha:
                omitidos += 1
                errores.append(f"Fila {i + 1}: fecha inválida ({fecha_str}).")
                continue

            ok_f, msg_f = validar_fecha_operativa(fecha)
            if not ok_f:
                omitidos += 1
                errores.append(f"Fila {i + 1}: {msg_f or 'fecha no admisible.'}")
                continue

            nacidos_vivos = _safe_int(nv_raw, default=-1)
            if nacidos_vivos < 0:
                omitidos += 1
                errores.append(f"Fila {i + 1}: nacidos vivos inválido.")
                continue

            destetados = _safe_int(dest_raw, default=0)
            peso_camada = _safe_float(peso_raw, default=0.0)
            momias = _safe_int(mom_raw, default=0)
            nacidos_muertos = _safe_int(nm_raw, default=0)
            recibidos = _safe_int(rec_raw, default=0)
            cedidos = _safe_int(ced_raw, default=0)
            muertos_postparto = _safe_int(mpp_raw, default=0)
            ced_post_parto = _safe_int(cpp_raw, default=0)

            msgs_cam = validar_balance_camada(
                linea=i + 1,
                nacidos_vivos=nacidos_vivos,
                destetados=destetados,
                momias=momias,
                nacidos_muertos=nacidos_muertos,
                recibidos=recibidos,
                cedidos=cedidos,
                muertos_postparto=muertos_postparto,
                peso_camada=peso_camada,
            )
            if msgs_cam:
                errores.extend(msgs_cam)
                omitidos += 1
                continue

            fecha_destete = fecha + timedelta(days=21)
            camada_ajustada = max(nacidos_vivos + recibidos - cedidos - muertos_postparto, 0)

            if peso_camada > 0 and camada_ajustada > 0:
                peso_promedio = round(peso_camada / float(camada_ajustada), 2)
            else:
                peso_promedio = (
                    round(peso_camada / float(nacidos_vivos), 2)
                    if (peso_camada > 0 and nacidos_vivos > 0)
                    else 0.0
                )

            if muertos_postparto > 0:
                muertos_maternidad = muertos_postparto
            else:
                if destetados > 0:
                    mm_calc = (
                        nacidos_vivos
                        - destetados
                        - nacidos_muertos
                        - momias
                        - cedidos
                        + recibidos
                    )
                    muertos_maternidad = max(0, mm_calc)
                else:
                    muertos_maternidad = 0

            padrillo = padrillo_manual or _padrillo_auto_desde_ins_df(madre, fecha, ins_df)
            id_evento = str(uuid.uuid4())

            data = {
                "id": id_evento,
                "fecha": fecha.strftime("%Y-%m-%d"),
                "madre": madre,
                "padrillo": padrillo,
                "nacidos_vivos": int(nacidos_vivos),
                "destetados": int(destetados),
                "peso_camada": float(peso_camada),
                "peso_promedio": float(peso_promedio),
                "momias": int(momias),
                "nacidos_muertos": int(nacidos_muertos),
                "muertos_maternidad": int(muertos_maternidad),
                "muertos_postparto": int(muertos_postparto),
                "fecha_destete": fecha_destete.strftime("%Y-%m-%d"),
                "observaciones": obs,
            }

            if "rec" in cols:
                data["rec"] = int(recibidos)
            if "ced" in cols:
                data["ced"] = int(cedidos)
            if "recibidos" in cols:
                data["recibidos"] = int(recibidos)
            if "cedidos" in cols:
                data["cedidos"] = int(cedidos)
            if "ced_post_parto" in cols:
                data["ced_post_parto"] = int(ced_post_parto)

            insert_cols = [c for c in data.keys() if c in cols]
            if not insert_cols:
                raise ValueError(
                    "La tabla nacimientos no tiene columnas compatibles para insertar."
                )

            parsed_batch.append(
                {
                    "line": i + 1,
                    "fecha": fecha,
                    "madre": madre,
                    "data": data,
                }
            )

        for item in parsed_batch:
            mk = normalizar_madre_key(item["madre"])
            otras = []
            if mk:
                for other in parsed_batch:
                    if other is item:
                        continue
                    if normalizar_madre_key(other["madre"]) == mk:
                        otras.append(other["fecha"])
            ok_iv, msg_iv = validar_intervalo_nuevo_parto(
                cur,
                item["madre"],
                item["fecha"],
                otras_fechas_misma_madre=otras or None,
            )
            if not ok_iv:
                item["_reject"] = msg_iv

        guardados = 0
        tabla_ia = get_inseminacion_table_name(conn)
        ia_cols: set[str] = set()
        numeric_llego = False
        pk_ia = "id"
        if tabla_ia:
            ia_cols, numeric_llego, pk_ia = _inseminacion_insert_meta(conn, tabla_ia)
            try:
                ia_om.ensure_ia_omitida_schema(conn, commit=False)
            except Exception:
                conn.rollback()
                raise

        detecciones: list[ia_om.IaOmitidaDeteccion] = []
        flat: Mapping[str, Any] = form_flat or {}
        confirmado = (flat.get("ia_resolucion_confirmada") or "").strip() in (
            "1",
            "true",
            "yes",
            "on",
        )

        if tabla_ia:
            for item in parsed_batch:
                if item.get("_reject"):
                    continue
                det = ia_om.detectar_ia_omitida_para_parto(
                    cur,
                    tabla_ia,
                    line=item["line"],
                    madre=item["madre"],
                    fecha_parto=item["fecha"],
                    padrillo_sugerido=item["data"].get("padrillo") or "",
                )
                item["_ia_det"] = det
                if det.necesita_resolucion:
                    detecciones.append(det)

        if detecciones and not confirmado:
            conn.rollback()
            return {
                "kind": "render_nuevo",
                "flashes": [
                    (
                        "⚠️ Hay partos sin inseminación casada en ventana de gestación. "
                        "Elegí una opción (A–E) en el cuadro de resolución antes de guardar.",
                        "warning",
                    )
                ],
                "ia_pendientes": [ia_om.deteccion_to_template_dict(d) for d in detecciones],
                "form_lists": form_lists,
            }

        for item in parsed_batch:
            if item.get("_reject"):
                errores.append(f"Fila {item['line']}: {item['_reject']}")
                omitidos += 1
                continue

            det: Optional[ia_om.IaOmitidaDeteccion] = item.get("_ia_det")
            res = (
                ia_om.parse_resolucion_form(flat, item["line"])
                if det and det.necesita_resolucion
                else {"opcion": "", "fecha_ia": "", "inseminacion_id": "", "justificacion": ""}
            )

            if det and det.necesita_resolucion:
                if not res["opcion"]:
                    errores.append(
                        f"Fila {item['line']}: falta opción de resolución IA omitida (A–E)."
                    )
                    omitidos += 1
                    continue
                if res["opcion"] == ia_om.OpcionResolucion.E_CANCELAR.value:
                    omitidos += 1
                    errores.append(f"Fila {item['line']}: cancelada (opción E).")
                    continue

            data = item["data"]
            insert_cols = [c for c in data.keys() if c in cols]
            if not insert_cols:
                raise ValueError(
                    "La tabla nacimientos no tiene columnas compatibles para insertar."
                )
            repo.insert_nacimiento_dynamic(conn, insert_cols, [data[c] for c in insert_cols])

            if det and det.necesita_resolucion and tabla_ia and res["opcion"]:
                fecha_ia_use = None
                if res["opcion"] in (
                    ia_om.OpcionResolucion.B_IA_ESTIMADA.value,
                    ia_om.OpcionResolucion.C_IA_CONFIRMADA.value,
                ):
                    if res["opcion"] == ia_om.OpcionResolucion.B_IA_ESTIMADA.value:
                        fecha_ia_use = det.fecha_ia_estimada
                    else:
                        fecha_ia_use = ia_om.resolver_fecha_ia_confirmada(
                            res["fecha_ia"], det.fecha_parto
                        )
                    madre_num = ia_om.madre_num_desde_key(det.madre_key)
                    if fecha_ia_use and madre_num is not None:
                        val_msgs = mensajes_validacion_inseminacion(
                            cur,
                            madre_num,
                            det.madre,
                            fecha_ia_use,
                            tabla=tabla_ia,
                            pk_col=pk_ia,
                            fecha_parto_vinculado=det.fecha_parto,
                            es_reconstruccion_omitida=True,
                        )
                        if val_msgs:
                            conn.rollback()
                            errores.append(
                                f"Fila {item['line']}: "
                                + "; ".join(val_msgs)
                            )
                            return {
                                "kind": "render_nuevo",
                                "flashes": [
                                    (
                                        "❌ No se guardó: revisá la resolución de IA omitida.",
                                        "danger",
                                    )
                                ],
                                "ia_pendientes": [
                                    ia_om.deteccion_to_template_dict(d) for d in detecciones
                                ],
                                "form_lists": form_lists,
                            }

                ia_pk = res["inseminacion_id"] or None
                if ia_pk:
                    try:
                        ia_pk = int(ia_pk)
                    except ValueError:
                        pass

                ok_ia, err_ia, _ = ia_om.aplicar_resolucion_ia_omitida(
                    cur,
                    conn,
                    tabla_ia,
                    ia_cols,
                    deteccion=det,
                    opcion=res["opcion"],
                    nacimiento_id=str(data["id"]),
                    padrillo=str(data.get("padrillo") or ""),
                    fecha_ia_confirmada=res["fecha_ia"],
                    inseminacion_id_vinculo=ia_pk,
                    justificacion=res["justificacion"],
                    numeric_llego=numeric_llego,
                    pk_col=pk_ia,
                )
                if not ok_ia:
                    conn.rollback()
                    errores.append(f"Fila {item['line']}: {err_ia or 'IA omitida rechazada.'}")
                    return {
                        "kind": "render_nuevo",
                        "flashes": [
                            ("❌ No se guardó por error en IA omitida.", "danger")
                        ],
                        "ia_pendientes": [
                            ia_om.deteccion_to_template_dict(d) for d in detecciones
                        ],
                        "form_lists": form_lists,
                    }

            guardados += 1

        conn.commit()

        if guardados > 0:
            msg = f"✅ Nacimientos: {guardados} evento(s) guardado(s)."
            if omitidos > 0:
                msg += f" Se omitieron {omitidos} fila(s)."
            flashes.append((msg, "success"))
        else:
            flashes.append(
                (
                    "⚠️ No se guardó ningún nacimiento (filas vacías o incompletas).",
                    "warning",
                )
            )

        if errores:
            preview = " | ".join(errores[:4])
            extra = "" if len(errores) <= 4 else f" ... (+{len(errores) - 4} más)"
            flashes.append(
                (f"⚠️ Se omitieron filas por errores: {preview}{extra}", "warning")
            )

        return {"kind": "redirect_list", "flashes": flashes}

    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        flashes.append((f"❌ Error al registrar: {str(e)}", "danger"))
        return {"kind": "redirect_nuevo", "flashes": flashes}
    finally:
        if cur:
            try:
                cur.close()
            except Exception:
                pass


def run_nacimientos_eliminar(conn, event_id: str) -> list[tuple[str, str]]:
    flashes: list[tuple[str, str]] = []
    try:
        n = repo.delete_nacimiento_by_id(conn, event_id)
        conn.commit()
        if n > 0:
            flashes.append(("✅ Evento eliminado correctamente.", "success"))
        else:
            flashes.append(("⚠️ No se encontró el evento a eliminar.", "warning"))
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        flashes.append((f"❌ Error al eliminar el evento: {str(e)}", "danger"))
    return flashes


def run_nacimientos_editar_get(conn, event_id: str) -> tuple[Optional[dict[str, Any]], list[tuple[str, str]]]:
    flashes: list[tuple[str, str]] = []
    cols = repo.list_table_column_names(conn, "nacimientos")
    if "id" not in cols:
        flashes.append(("❌ La tabla 'nacimientos' no tiene columna 'id'.", "danger"))
        return None, flashes
    row = repo.fetch_nacimiento_by_id(conn, event_id)
    if not row:
        flashes.append(("⚠️ Evento no encontrado.", "warning"))
        return None, flashes
    evento_dict = {k: ("" if v is None else v) for k, v in dict(row).items()}
    return evento_dict, flashes


def run_nacimientos_editar_post(
    conn, event_id: str, form: Mapping[str, Any]
) -> dict[str, Any]:
    """
    Retorno:
      {"kind": "redirect_list", "scroll_to": id, "flashes": [...]}
      {"kind": "redirect_editar", "flashes": [...]}
      {"kind": "redirect_list", "flashes": [...]}  # errores varios
    """
    flashes: list[tuple[str, str]] = []
    cur = None
    try:
        cur = conn.cursor()
        cols = repo.list_table_column_names(conn, "nacimientos")
        if "id" not in cols:
            flashes.append(("❌ La tabla 'nacimientos' no tiene columna 'id'.", "danger"))
            return {"kind": "redirect_list", "flashes": flashes}

        row = repo.fetch_nacimiento_by_id(conn, event_id)
        if not row:
            flashes.append(("⚠️ Evento no encontrado.", "warning"))
            return {"kind": "redirect_list", "flashes": flashes}
        evento_base = {k: ("" if v is None else v) for k, v in dict(row).items()}

        id_form = (form.get("id") or str(event_id)).strip()
        if id_form != str(event_id):
            flashes.append(
                (
                    "❌ El ID del registro no coincide. No se actualizó para evitar duplicados.",
                    "danger",
                )
            )
            return {"kind": "redirect_list", "flashes": flashes}

        fecha_str = form.get("fecha")
        madre = (form.get("madre") or "").strip()
        padrillo = (form.get("padrillo") or "").strip()
        nacidos_vivos = _safe_int(form.get("nacidos_vivos"), default=0)
        destetados = _safe_int(form.get("destetados"), default=0)
        cedidos = _safe_int(form.get("ced"), default=0)
        recibidos = _safe_int(form.get("rec"), default=0)
        if not form.get("ced") and form.get("cedidos"):
            cedidos = _safe_int(form.get("cedidos"), default=0)
        if not form.get("rec") and form.get("recibidos"):
            recibidos = _safe_int(form.get("recibidos"), default=0)
        muertos_postparto = _safe_int(form.get("muertos_postparto"), default=0)
        ced_post_parto = _safe_int(form.get("ced_post_parto"), default=0)
        peso_camada = _safe_float(form.get("peso_camada"), default=0.0)
        momias = _safe_int(form.get("momias"), default=0)
        nacidos_muertos = _safe_int(form.get("nacidos_muertos"), default=0)
        observaciones = (form.get("observaciones") or "").strip()

        fecha_dt = _parse_fecha(fecha_str or "")
        if not fecha_dt:
            flashes.append(("❌ Fecha inválida.", "danger"))
            return {"kind": "redirect_editar", "flashes": flashes}

        ok_f, msg_f = validar_fecha_operativa(fecha_dt)
        if not ok_f:
            flashes.append((f"❌ No se puede guardar: {msg_f or 'fecha no admisible.'}", "danger"))
            return {"kind": "redirect_editar", "flashes": flashes}

        msgs_cam = validar_balance_camada(
            prefijo="Registro:",
            nacidos_vivos=nacidos_vivos,
            destetados=destetados,
            momias=momias,
            nacidos_muertos=nacidos_muertos,
            recibidos=recibidos,
            cedidos=cedidos,
            muertos_postparto=muertos_postparto,
            peso_camada=peso_camada,
        )
        if msgs_cam:
            for m in msgs_cam:
                flashes.append((f"❌ {m}", "danger"))
            return {"kind": "redirect_editar", "flashes": flashes}

        fecha_destete = fecha_dt + timedelta(days=21)
        considerados = max(nacidos_vivos + recibidos - cedidos - muertos_postparto, 0)
        if peso_camada > 0 and considerados > 0:
            peso_promedio = round(peso_camada / float(considerados), 2)
        else:
            peso_promedio = (
                round(peso_camada / float(nacidos_vivos), 2)
                if (peso_camada > 0 and nacidos_vivos > 0)
                else 0.0
            )

        if muertos_postparto > 0:
            muertos_maternidad = muertos_postparto
        else:
            if destetados > 0:
                mm_calc = (
                    nacidos_vivos
                    - destetados
                    - nacidos_muertos
                    - momias
                    - cedidos
                    + recibidos
                )
                muertos_maternidad = max(0, mm_calc)
            else:
                muertos_maternidad = 0

        data = {
            "fecha": fecha_dt.strftime("%Y-%m-%d"),
            "madre": madre,
            "padrillo": padrillo if padrillo else None,
            "nacidos_vivos": int(nacidos_vivos),
            "destetados": int(destetados),
            "peso_camada": float(peso_camada),
            "momias": int(momias),
            "nacidos_muertos": int(nacidos_muertos),
            "observaciones": observaciones,
            "fecha_destete": fecha_destete.strftime("%Y-%m-%d"),
            "peso_promedio": float(peso_promedio),
            "muertos_maternidad": int(muertos_maternidad),
            "muertos_postparto": int(muertos_postparto),
        }
        if "rec" in cols:
            data["rec"] = int(recibidos)
        if "ced" in cols:
            data["ced"] = int(cedidos)
        if "recibidos" in cols:
            data["recibidos"] = int(recibidos)
        if "cedidos" in cols:
            data["cedidos"] = int(cedidos)
        if "ced_post_parto" in cols:
            data["ced_post_parto"] = int(ced_post_parto)

        set_cols = [c for c in data.keys() if c in cols]
        if not set_cols:
            flashes.append(
                ("❌ No se pudieron determinar columnas a actualizar en 'nacimientos'.", "danger")
            )
            return {"kind": "redirect_list", "flashes": flashes}

        ok_iv, msg_iv = validar_intervalo_nuevo_parto(
            cur, madre, fecha_dt, exclude_id=str(event_id)
        )
        if not ok_iv:
            flashes.append((f"❌ No se puede guardar: {msg_iv}", "danger"))
            return {"kind": "redirect_editar", "flashes": flashes}

        tabla_ia = get_inseminacion_table_name(conn)
        confirmado = (form.get("ia_resolucion_confirmada") or "").strip() in (
            "1",
            "true",
            "yes",
            "on",
        )
        if tabla_ia:
            try:
                ia_om.ensure_ia_omitida_schema(conn, commit=False)
            except Exception:
                conn.rollback()
                raise
            det = ia_om.detectar_ia_omitida_para_parto(
                cur,
                tabla_ia,
                line=1,
                madre=madre,
                fecha_parto=fecha_dt,
                padrillo_sugerido=padrillo,
            )
            if det.necesita_resolucion and not confirmado:
                conn.rollback()
                return {
                    "kind": "render_editar",
                    "evento": {**evento_base, **data, "id": event_id},
                    "ia_pendientes": [ia_om.deteccion_to_template_dict(det)],
                    "flashes": [
                        (
                            "⚠️ Este parto no tiene IA casada. Elegí resolución A–E antes de guardar.",
                            "warning",
                        )
                    ],
                }
            if det.necesita_resolucion and confirmado:
                res = ia_om.parse_resolucion_form(form, 1)
                if not res["opcion"] or res["opcion"] == ia_om.OpcionResolucion.E_CANCELAR.value:
                    flashes.append(("❌ Edición cancelada (opción E o sin opción).", "warning"))
                    return {"kind": "redirect_editar", "flashes": flashes}
                ia_cols, numeric_llego, pk_ia = _inseminacion_insert_meta(conn, tabla_ia)
                ia_pk = res["inseminacion_id"] or None
                if ia_pk:
                    try:
                        ia_pk = int(ia_pk)
                    except ValueError:
                        pass
                ok_ia, err_ia, _ = ia_om.aplicar_resolucion_ia_omitida(
                    cur,
                    conn,
                    tabla_ia,
                    ia_cols,
                    deteccion=det,
                    opcion=res["opcion"],
                    nacimiento_id=str(event_id),
                    padrillo=padrillo,
                    fecha_ia_confirmada=res["fecha_ia"],
                    inseminacion_id_vinculo=ia_pk,
                    justificacion=res["justificacion"],
                    numeric_llego=numeric_llego,
                    pk_col=pk_ia,
                )
                if not ok_ia:
                    conn.rollback()
                    flashes.append((f"❌ {err_ia or 'IA omitida rechazada.'}", "danger"))
                    return {
                        "kind": "render_editar",
                        "evento": {**evento_base, **data, "id": event_id},
                        "ia_pendientes": [ia_om.deteccion_to_template_dict(det)],
                        "flashes": flashes,
                    }

        rc = repo.update_nacimiento_dynamic(conn, set_cols, [data[c] for c in set_cols], str(event_id))
        if rc != 1:
            conn.rollback()
            flashes.append(
                (
                    "❌ No se pudo actualizar el registro de forma unívoca. Se canceló para evitar duplicados.",
                    "danger",
                )
            )
            return {"kind": "redirect_list", "flashes": flashes}

        conn.commit()
        flashes.append(("✅ Evento actualizado correctamente.", "success"))
        return {"kind": "redirect_list", "scroll_to": str(event_id), "flashes": flashes}

    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        flashes.append((f"❌ Error al editar: {str(e)}", "danger"))
        return {"kind": "redirect_list", "flashes": flashes}
    finally:
        if cur:
            try:
                cur.close()
            except Exception:
                pass


def build_estadisticas_nacimientos_context(conn) -> tuple[Optional[dict[str, Any]], Optional[tuple[str, int]]]:
    rows = repo.fetch_all_nacimientos_as_dicts(conn)
    df = pd.DataFrame(rows)
    obj_rows = repo.fetch_all_objetivos_as_dicts(conn)
    objetivos_df = pd.DataFrame(obj_rows)
    try:
        objetivos_df.columns = objetivos_df.columns.str.strip().str.lower()
        objetivos_df["seccion"] = objetivos_df["seccion"].astype(str).str.strip().str.lower()
        objetivos_df["metrica"] = objetivos_df["metrica"].astype(str).str.strip().str.lower()
        objetivos_df["tipo"] = objetivos_df["tipo"].astype(str).str.strip().str.lower()
        objetivos_df = objetivos_df[objetivos_df["seccion"] == "nacimientos"]
    except Exception:
        objetivos_df = pd.DataFrame(columns=["metrica", "tipo", "valor"])

    pack = estadisticas_nacimientos_template_kwargs(df, objetivos_df)
    ctx, err = pack
    if ctx is None:
        return None, err
    return ctx, None


def build_estadisticas_nacimientos_dinamicas_context(
    conn, request_args: Mapping[str, Any]
) -> Any:
    rows = repo.fetch_all_nacimientos_as_dicts(conn)
    df = pd.DataFrame(rows)
    out = estadisticas_nacimientos_dinamicas_template_kwargs(df, request_args)
    if isinstance(out, tuple):
        return out
    return out


def build_informe_pdf_template_context(
    conn,
    semana: Optional[int],
    anio: int,
) -> tuple[Optional[tuple[str, int]], dict[str, Any]]:
    """Lee nacimientos y delega la transformación en ``domain_informe_pdf``."""
    rows = repo.fetch_all_nacimientos_as_dicts(conn)
    df = pd.DataFrame(rows)
    return build_informe_pdf_template_context_from_df(df, semana, anio)


def run_conflicto_intervalo_ignorar(id_a: str, id_b: str) -> list[tuple[str, str]]:
    """Persistir par de IDs ignorados para alertas de intervalo (archivo JSON)."""
    from services.nacimientos_conflictos_ignorados import save_append_pair

    flashes: list[tuple[str, str]] = []
    try:
        save_append_pair(id_a, id_b)
        flashes.append(
            (
                "✅ Conflicto marcado como validado: no volverá a mostrarse en este aviso.",
                "success",
            )
        )
    except Exception as e:
        flashes.append((f"❌ No se pudo guardar: {e}", "danger"))
    return flashes
