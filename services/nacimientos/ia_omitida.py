"""
IA omitida al registrar partos: detección, opciones de resolución (A–E), persistencia transaccional y auditoría.

No importar ``app`` desde aquí.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Any, Mapping, Optional

from utils.repro import DIAS_GESTACION, VENTANA_AMPLIA
from utils.repro_normalization import get_inseminacion_table_name, normalizar_madre_key
from utils.repro_validation import existe_otra_inseminacion_misma_fecha_madre

log = logging.getLogger("agricerdos.ia_omitida")

VENTANA_GESTACION = VENTANA_AMPLIA  # 110–130 d, coherente con matching sensibilidad / DNP

# Procedencia persistida en columna ``ia_procedencia`` (inseminación).
PROCEDENCIA_REGISTRO_NORMAL = "registro_normal"
PROCEDENCIA_ESTIMADA_114 = "reconstruida_omitida_estimada"
PROCEDENCIA_CONFIRMADA = "reconstruida_omitida_confirmada"
PROCEDENCIA_VINCULADA = "reconstruida_vinculo_existente"
PROCEDENCIA_SIN_IA_DECLARADO = "parto_sin_ia_declarado"


class OpcionResolucion(str, Enum):
    """Opciones del modal de inconsistencia (formulario de nacimientos)."""

    A_SOLO_PARTO = "A"  # parto sin reconstruir IA (auditoría explícita)
    B_IA_ESTIMADA = "B"  # fecha_ia = parto − 114 d
    C_IA_CONFIRMADA = "C"  # fecha_ia ingresada por el usuario
    D_VINCULAR_EXISTENTE = "D"  # actualizar fila IA existente
    E_CANCELAR = "E"  # no guardar esta fila en este envío


@dataclass(frozen=True)
class IaOmitidaDeteccion:
    line: int
    madre: str
    madre_key: str
    fecha_parto: date
    padrillo_sugerido: str
    fecha_ia_estimada: date
    ia_en_ventana: list[dict[str, Any]]
    candidatas_vincular: list[dict[str, Any]]
    necesita_resolucion: bool
    motivo: str


def _sql_ident(nombre: str) -> str:
    if not nombre or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", nombre):
        raise ValueError("identificador SQL no permitido")
    return nombre


def _madre_num_desde_key(mk: str) -> Optional[int]:
    if not mk:
        return None
    try:
        return int(mk)
    except ValueError:
        return None


def dias_gestacion_desde_ia(fecha_ia: date, fecha_parto: date) -> int:
    return (fecha_parto - fecha_ia).days


def ia_cubre_parto(fecha_ia: date, fecha_parto: date) -> bool:
    d = dias_gestacion_desde_ia(fecha_ia, fecha_parto)
    return VENTANA_GESTACION[0] <= d <= VENTANA_GESTACION[1]


def fecha_ia_estimada_desde_parto(fecha_parto: date) -> date:
    return fecha_parto - timedelta(days=DIAS_GESTACION)


def build_idempotency_key(
    *,
    madre_key: str,
    fecha_parto: date,
    opcion: str,
    fecha_ia: Optional[date],
    inseminacion_id: Optional[Any],
    nacimiento_id: Optional[str],
) -> str:
    payload = {
        "madre_key": madre_key,
        "fecha_parto": fecha_parto.isoformat(),
        "opcion": opcion,
        "fecha_ia": fecha_ia.isoformat() if fecha_ia else None,
        "inseminacion_id": str(inseminacion_id) if inseminacion_id is not None else None,
        "nacimiento_id": nacimiento_id,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def list_column_names(conn, table: str) -> set[str]:
    from repositories import nacimientos_repository as nrepo

    return nrepo.list_table_column_names(conn, table)


def ensure_ia_omitida_schema(conn, *, commit: bool = True) -> None:
    """
    DDL idempotente: columnas en tabla IA + tabla ``auditoria_ia_omitida``.
    Seguro llamar desde script de migración o tests con PG efímero.
    """
    tab = get_inseminacion_table_name(conn)
    if not tab:
        log.warning("ia_omitida: no hay tabla de inseminación; omitiendo columnas IA")
        tab = None
    cur = conn.cursor()
    try:
        if tab:
            t = _sql_ident(tab)
            for stmt in (
                f'ALTER TABLE "{t}" ADD COLUMN IF NOT EXISTS ia_reconstruida BOOLEAN DEFAULT FALSE',
                f'ALTER TABLE "{t}" ADD COLUMN IF NOT EXISTS ia_procedencia TEXT',
                f'ALTER TABLE "{t}" ADD COLUMN IF NOT EXISTS nacimiento_id_vinculo TEXT',
                f'ALTER TABLE "{t}" ADD COLUMN IF NOT EXISTS justificacion_ia_omitida TEXT',
            ):
                cur.execute(stmt)
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS auditoria_ia_omitida (
                id TEXT PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                madre_key TEXT NOT NULL,
                fecha_parto DATE NOT NULL,
                nacimiento_id TEXT,
                inseminacion_id TEXT,
                opcion_resolucion CHAR(1) NOT NULL,
                ia_procedencia TEXT,
                fecha_ia_usada DATE,
                justificacion TEXT,
                idempotency_key TEXT NOT NULL UNIQUE,
                payload_json JSONB
            )
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_auditoria_ia_omitida_madre_parto
            ON auditoria_ia_omitida (madre_key, fecha_parto)
            """
        )
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def madre_num_desde_key(mk: str) -> Optional[int]:
    return _madre_num_desde_key(mk)


def resolver_fecha_ia_confirmada(raw: str, fecha_parto: date) -> Optional[date]:
    return _resolver_fecha_ia_confirmada(raw, fecha_parto)


def _fetch_ias_madre(cur, tabla: str, madre_key: str) -> list[dict[str, Any]]:
    import psycopg2.extras

    madre_num = _madre_num_desde_key(madre_key)
    if madre_num is None:
        return []
    t = _sql_ident(tabla)
    cur.execute(
        f"""
        SELECT *
        FROM "{t}"
        WHERE madre = %s
        ORDER BY fecha ASC NULLS LAST
        """,
        (madre_num,),
    )
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    out = []
    for row in rows:
        out.append(dict(zip(cols, row)))
    return out


def _row_fecha_ia(row: Mapping[str, Any]) -> Optional[date]:
    v = row.get("fecha")
    if v is None:
        return None
    if isinstance(v, date) and not hasattr(v, "hour"):
        return v
    if hasattr(v, "date"):
        return v.date()
    s = str(v).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _serialize_ia_row(row: Mapping[str, Any]) -> dict[str, Any]:
    pk = row.get("id")
    f_ia = _row_fecha_ia(row)
    return {
        "id": pk,
        "fecha": f_ia.isoformat() if f_ia else None,
        "padrillo": row.get("padrillo"),
        "llego_a_parto": row.get("llego_a_parto"),
        "ia_reconstruida": bool(row.get("ia_reconstruida")),
        "ia_procedencia": row.get("ia_procedencia"),
    }


def detectar_ia_omitida_para_parto(
    cur,
    tabla_ia: str,
    *,
    line: int,
    madre: str,
    fecha_parto: date,
    padrillo_sugerido: str = "",
) -> IaOmitidaDeteccion:
    mk = normalizar_madre_key(madre) or ""
    estimada = fecha_ia_estimada_desde_parto(fecha_parto)
    ias = _fetch_ias_madre(cur, tabla_ia, mk) if mk else []

    en_ventana: list[dict[str, Any]] = []
    fuera: list[dict[str, Any]] = []
    for row in ias:
        f_ia = _row_fecha_ia(row)
        if not f_ia:
            continue
        ser = _serialize_ia_row(row)
        if ia_cubre_parto(f_ia, fecha_parto):
            # parto ya vinculado a otra IA reconstruida con otro nacimiento → aún puede requerir revisión
            en_ventana.append(ser)
        else:
            fuera.append(ser)

    if en_ventana:
        return IaOmitidaDeteccion(
            line=line,
            madre=madre,
            madre_key=mk,
            fecha_parto=fecha_parto,
            padrillo_sugerido=padrillo_sugerido,
            fecha_ia_estimada=estimada,
            ia_en_ventana=en_ventana,
            candidatas_vincular=fuera[-5:],  # las más recientes fuera de ventana
            necesita_resolucion=False,
            motivo="existe_ia_en_ventana_gestacion",
        )

    return IaOmitidaDeteccion(
        line=line,
        madre=madre,
        madre_key=mk,
        fecha_parto=fecha_parto,
        padrillo_sugerido=padrillo_sugerido,
        fecha_ia_estimada=estimada,
        ia_en_ventana=[],
        candidatas_vincular=fuera[-8:],
        necesita_resolucion=True,
        motivo="sin_ia_en_ventana_gestacion",
    )


def _audit_exists(cur, idempotency_key: str) -> bool:
    cur.execute(
        "SELECT 1 FROM auditoria_ia_omitida WHERE idempotency_key = %s LIMIT 1",
        (idempotency_key,),
    )
    return cur.fetchone() is not None


def _insert_audit(
    cur,
    *,
    madre_key: str,
    fecha_parto: date,
    nacimiento_id: Optional[str],
    inseminacion_id: Optional[Any],
    opcion: str,
    procedencia: str,
    fecha_ia_usada: Optional[date],
    justificacion: str,
    idempotency_key: str,
    payload: dict[str, Any],
) -> None:
    cur.execute(
        """
        INSERT INTO auditoria_ia_omitida (
            id, madre_key, fecha_parto, nacimiento_id, inseminacion_id,
            opcion_resolucion, ia_procedencia, fecha_ia_usada, justificacion,
            idempotency_key, payload_json
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
        """,
        (
            str(uuid.uuid4()),
            madre_key,
            fecha_parto,
            nacimiento_id,
            str(inseminacion_id) if inseminacion_id is not None else None,
            opcion,
            procedencia,
            fecha_ia_usada,
            justificacion or None,
            idempotency_key,
            json.dumps(payload, ensure_ascii=False),
        ),
    )


def _llego_a_parto_valor(numeric_cols: bool) -> Any:
    return 1 if numeric_cols else "Sí"


def _resolver_fecha_ia_confirmada(raw: str, fecha_parto: date) -> Optional[date]:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        d = date.fromisoformat(s[:10])
    except ValueError:
        return None
    if not ia_cubre_parto(d, fecha_parto):
        return None
    return d


def aplicar_resolucion_ia_omitida(
    cur,
    conn,
    tabla_ia: str,
    ia_cols: set[str],
    *,
    deteccion: IaOmitidaDeteccion,
    opcion: str,
    nacimiento_id: str,
    padrillo: str,
    fecha_ia_confirmada: Optional[str] = None,
    inseminacion_id_vinculo: Optional[Any] = None,
    justificacion: str = "",
    numeric_llego: bool = False,
    pk_col: str = "id",
) -> tuple[bool, Optional[str], Optional[Any]]:
    """
    Ejecuta la opción elegida en la misma transacción que el parto.
    Devuelve (ok, mensaje_error, inseminacion_id_afectada).
    """
    op = (opcion or "").strip().upper()
    if op == OpcionResolucion.E_CANCELAR.value:
        return False, "Registro cancelado por el usuario (opción E).", None

    mk = deteccion.madre_key
    fp = deteccion.fecha_parto
    madre_num = _madre_num_desde_key(mk)
    if madre_num is None:
        return False, "Madre no numérica; no se puede reconstruir IA.", None

    t = _sql_ident(tabla_ia)
    pk = _sql_ident(pk_col)

    fecha_ia: Optional[date] = None
    procedencia = PROCEDENCIA_SIN_IA_DECLARADO
    ia_id: Any = None
    reconstruida = False

    if op == OpcionResolucion.A_SOLO_PARTO.value:
        procedencia = PROCEDENCIA_SIN_IA_DECLARADO
    elif op == OpcionResolucion.B_IA_ESTIMADA.value:
        fecha_ia = deteccion.fecha_ia_estimada
        procedencia = PROCEDENCIA_ESTIMADA_114
        reconstruida = True
        if not (justificacion or "").strip():
            return False, "Opción B requiere justificación.", None
    elif op == OpcionResolucion.C_IA_CONFIRMADA.value:
        fecha_ia = _resolver_fecha_ia_confirmada(fecha_ia_confirmada or "", fp)
        if not fecha_ia:
            return (
                False,
                "Opción C: fecha de IA inválida o fuera de ventana de gestación (110–130 días).",
                None,
            )
        procedencia = PROCEDENCIA_CONFIRMADA
        reconstruida = True
        if not (justificacion or "").strip():
            return False, "Opción C requiere justificación.", None
    elif op == OpcionResolucion.D_VINCULAR_EXISTENTE.value:
        if inseminacion_id_vinculo is None:
            return False, "Opción D: falta elegir la inseminación a vincular.", None
        procedencia = PROCEDENCIA_VINCULADA
        ia_id = inseminacion_id_vinculo
    else:
        return False, f"Opción de resolución desconocida: {opcion}", None

    idem = build_idempotency_key(
        madre_key=mk,
        fecha_parto=fp,
        opcion=op,
        fecha_ia=fecha_ia,
        inseminacion_id=ia_id,
        nacimiento_id=nacimiento_id,
    )
    if _audit_exists(cur, idem):
        log.info("ia_omitida: idempotencia — ya aplicado %s", idem[:12])
        return True, None, ia_id

    if op in (OpcionResolucion.B_IA_ESTIMADA.value, OpcionResolucion.C_IA_CONFIRMADA.value):
        assert fecha_ia is not None
        if existe_otra_inseminacion_misma_fecha_madre(
            cur, tabla_ia, pk_col, madre_num, fecha_ia
        ):
            return False, "Ya existe otra IA para esta madre en la fecha indicada.", None

        llego = _llego_a_parto_valor(numeric_llego)
        pad = padrillo or deteccion.padrillo_sugerido or None
        obs = (justificacion or "").strip()
        if obs:
            obs = f"[IA omitida reconstruida] {obs}"

        cols = ["fecha", "madre", "fecha_parto", "padrillo", "llego_a_parto", "observaciones"]
        vals: list[Any] = [fecha_ia, madre_num, fp, pad, llego, obs]
        if "repitio" in ia_cols:
            cols.append("repitio")
            vals.append(0 if numeric_llego else "No")
        if "aborto" in ia_cols:
            cols.append("aborto")
            vals.append(0 if numeric_llego else "No")
        if "dias_caidos" in ia_cols:
            cols.append("dias_caidos")
            vals.append("–")

        if "ia_reconstruida" in ia_cols:
            cols.append("ia_reconstruida")
            vals.append(True)
        if "ia_procedencia" in ia_cols:
            cols.append("ia_procedencia")
            vals.append(procedencia)
        if "nacimiento_id_vinculo" in ia_cols:
            cols.append("nacimiento_id_vinculo")
            vals.append(str(nacimiento_id))
        if "justificacion_ia_omitida" in ia_cols:
            cols.append("justificacion_ia_omitida")
            vals.append((justificacion or "").strip() or None)

        col_sql = ", ".join(f'"{c}"' for c in cols)
        ph = ", ".join(["%s"] * len(cols))
        returning = f' RETURNING "{pk}"' if pk_col in ia_cols or True else ""
        cur.execute(
            f'INSERT INTO "{t}" ({col_sql}) VALUES ({ph}){returning}',
            vals,
        )
        row = cur.fetchone()
        ia_id = row[0] if row else None

    elif op == OpcionResolucion.D_VINCULAR_EXISTENTE.value:
        sets = ['fecha_parto = %s', 'llego_a_parto = %s']
        params: list[Any] = [fp, _llego_a_parto_valor(numeric_llego)]
        if "nacimiento_id_vinculo" in ia_cols:
            sets.append("nacimiento_id_vinculo = %s")
            params.append(str(nacimiento_id))
        if "ia_procedencia" in ia_cols:
            sets.append("ia_procedencia = %s")
            params.append(procedencia)
        if "justificacion_ia_omitida" in ia_cols and justificacion:
            sets.append("justificacion_ia_omitida = %s")
            params.append(justificacion.strip())
        params.append(ia_id)
        cur.execute(
            f'UPDATE "{t}" SET {", ".join(sets)} WHERE "{pk}" = %s',
            params,
        )
        if cur.rowcount != 1:
            return False, "No se pudo vincular la inseminación elegida.", None

    elif op == OpcionResolucion.A_SOLO_PARTO.value:
        pass

    _insert_audit(
        cur,
        madre_key=mk,
        fecha_parto=fp,
        nacimiento_id=nacimiento_id,
        inseminacion_id=ia_id,
        opcion=op,
        procedencia=procedencia,
        fecha_ia_usada=fecha_ia,
        justificacion=justificacion,
        idempotency_key=idem,
        payload={
            "line": deteccion.line,
            "madre": deteccion.madre,
            "motivo_deteccion": deteccion.motivo,
            "reconstruida": reconstruida,
        },
    )
    return True, None, ia_id


def parse_resolucion_form(
    form: Mapping[str, Any], line: int
) -> dict[str, str]:
    prefix = f"ia_res_{line}_"
    return {
        "opcion": (form.get(prefix + "opcion") or "").strip().upper(),
        "fecha_ia": (form.get(prefix + "fecha_ia") or "").strip(),
        "inseminacion_id": (form.get(prefix + "ia_id") or "").strip(),
        "justificacion": (form.get(prefix + "justificacion") or "").strip(),
    }


def deteccion_to_template_dict(d: IaOmitidaDeteccion) -> dict[str, Any]:
    return {
        "line": d.line,
        "madre": d.madre,
        "fecha_parto": d.fecha_parto.isoformat(),
        "padrillo_sugerido": d.padrillo_sugerido,
        "fecha_ia_estimada": d.fecha_ia_estimada.isoformat(),
        "ia_en_ventana": d.ia_en_ventana,
        "candidatas_vincular": d.candidatas_vincular,
        "necesita_resolucion": d.necesita_resolucion,
        "motivo": d.motivo,
    }