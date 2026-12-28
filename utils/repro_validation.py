# -*- coding: utf-8 -*-
"""
Reglas de negocio reproductivas en carga (validación tipo “producto”).

Centraliza coherencia de fechas, balances de camada e IA vs historial de partos.
Las métricas y el contrato de columnas siguen en `utils/repro_normalization`.

No importar `app` desde aquí (evitar ciclos).
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from utils.repro_normalization import ANALISIS_YEAR_MAX, ANALISIS_YEAR_MIN, normalizar_madre_key

# Límite superior razonable de nacidos vivos por parto (evita errores de tipeo).
MAX_NACIDOS_VIVOS_CAMADA = 35


def validar_fecha_operativa(
    d: date,
    *,
    permitir_futuro: bool = False,
    hoy: Optional[date] = None,
) -> tuple[bool, Optional[str]]:
    """
    Fechas admisibles para carga operativa: rango de años analizables y, por defecto,
    no fechas futuras (evita errores al cargar con año mal puesto).
    """
    if d.year < ANALISIS_YEAR_MIN or d.year > ANALISIS_YEAR_MAX:
        return (
            False,
            f"fecha fuera del rango operativo ({ANALISIS_YEAR_MIN}–{ANALISIS_YEAR_MAX}).",
        )
    if not permitir_futuro:
        ref = hoy or date.today()
        if d > ref:
            return False, "la fecha no puede ser posterior a hoy."
    return True, None


def validar_balance_camada(
    *,
    linea: int = 1,
    prefijo: Optional[str] = None,
    nacidos_vivos: int,
    destetados: int,
    momias: int,
    nacidos_muertos: int,
    recibidos: int,
    cedidos: int,
    muertos_postparto: int,
    peso_camada: float,
) -> list[str]:
    """
    Coherencia física de la camada: no se puede destetar o mover más animales
    de los que la fila permite (cruza vivos + recibidos con salidas y muertes).

    Devuelve lista de mensajes (vacía si OK). Por defecto prefijo "Fila N:"; en edición
    pasar prefijo=\"Registro:\" u otro texto.
    """
    err: list[str] = []
    pfx = prefijo if prefijo is not None else f"Fila {linea}:"

    if nacidos_vivos > MAX_NACIDOS_VIVOS_CAMADA:
        err.append(f"{pfx} nacidos vivos ({nacidos_vivos}) supera el máximo permitido ({MAX_NACIDOS_VIVOS_CAMADA}).")

    if peso_camada > 0 and nacidos_vivos <= 0:
        err.append(f"{pfx} hay peso de camada pero nacidos vivos es cero.")

    # Todo no negativo (defensa; suele venir ya normalizado)
    for nombre, val in (
        ("destetados", destetados),
        ("momias", momias),
        ("nacidos muertos", nacidos_muertos),
        ("recibidos", recibidos),
        ("cedidos", cedidos),
        ("muertos postparto", muertos_postparto),
    ):
        if val < 0:
            err.append(f"{pfx} {nombre} no puede ser negativo.")

    if err:
        return err

    # Lo contabilizado al inicio (vivos al nacer + transferencias netas típicas)
    base = nacidos_vivos + recibidos
    # Salidas y muertes que compiten con lo que podría llegar a destete
    salidas = cedidos + destetados + nacidos_muertos + momias + muertos_postparto
    if salidas > base:
        err.append(
            f"{pfx} inconsistencia: cedidos+destetados+muertos+momías+mpp ({salidas}) "
            f"supera nacidos vivos+recibidos ({base})."
        )

    return err


def validar_ia_posterior_ultimo_parto(
    cur,
    madre_texto: str,
    fecha_ia: date,
) -> tuple[bool, Optional[str]]:
    """
    Una nueva IA debe ser posterior al último parto registrado de esa madre
    (misma clave numérica que el resto del sistema).
    """
    mk = normalizar_madre_key(madre_texto)
    if not mk:
        return True, None

    from services.nacimientos_intervalo import fechas_partos_misma_madre_db

    fechas = fechas_partos_misma_madre_db(cur, mk)
    if not fechas:
        return True, None
    ultimo = max(fechas)
    if fecha_ia <= ultimo:
        return (
            False,
            f"la fecha de IA debe ser posterior al último parto registrado ({ultimo.isoformat()}).",
        )
    return True, None


def _sql_ident_seguro(nombre: str) -> str:
    """Nombres de tabla/columna desde el esquema interno (no texto de usuario)."""
    if not nombre or any(c in nombre for c in ';"\'()'):
        raise ValueError("identificador SQL no permitido")
    return nombre


def existe_otra_inseminacion_misma_fecha_madre(
    cur,
    tabla: str,
    pk_col: str,
    madre_num,
    fecha_ia: date,
    exclude_pk: Optional[int] = None,
) -> bool:
    """
    True si ya hay otra fila con la misma madre y fecha (opcionalmente excluye un PK al editar).
    """
    t = _sql_ident_seguro(tabla)
    pk = _sql_ident_seguro(pk_col)
    q = f'SELECT 1 FROM "{t}" WHERE madre = %s AND fecha::date = %s'
    params: list = [madre_num, fecha_ia]
    if exclude_pk is not None:
        q += f' AND "{pk}" <> %s'
        params.append(exclude_pk)
    q += " LIMIT 1"
    cur.execute(q, params)
    return cur.fetchone() is not None


def mensajes_validacion_inseminacion(
    cur,
    madre_num,
    madre_raw: str,
    fecha_ia: date,
    *,
    tabla: str = "inseminacion",
    pk_col: str = "id",
    exclude_pk: Optional[int] = None,
    fecha_parto_vinculado: Optional[date] = None,
    es_reconstruccion_omitida: bool = False,
) -> list[str]:
    """
    Reglas de negocio para un evento de IA (alta o edición).
    Devuelve mensajes cortos sin prefijo "Fila" (para flash o para anteponer prefijo).
    """
    msgs: list[str] = []

    ok_f, msg_f = validar_fecha_operativa(fecha_ia)
    if not ok_f and msg_f:
        msgs.append(msg_f)

    if es_reconstruccion_omitida and fecha_parto_vinculado is not None:
        # IA reconstruida al cargar el parto: debe quedar antes del parto vinculado y
        # después del parto anterior (si existe), no usar solo «último parto en BD».
        mk = normalizar_madre_key(madre_raw)
        if mk:
            from services.nacimientos_intervalo import fechas_partos_misma_madre_db

            fechas = fechas_partos_misma_madre_db(cur, mk)
            ultimo_previo = None
            for f in sorted(fechas):
                if f < fecha_parto_vinculado:
                    ultimo_previo = f
            if ultimo_previo and fecha_ia <= ultimo_previo:
                msgs.append(
                    f"la IA reconstruida debe ser posterior al parto anterior ({ultimo_previo.isoformat()})."
                )
            if fecha_ia >= fecha_parto_vinculado:
                msgs.append(
                    f"la IA reconstruida debe ser anterior al parto registrado ({fecha_parto_vinculado.isoformat()})."
                )
    else:
        ok_p, msg_p = validar_ia_posterior_ultimo_parto(cur, madre_raw, fecha_ia)
        if not ok_p and msg_p:
            msgs.append(msg_p)

    if existe_otra_inseminacion_misma_fecha_madre(
        cur, tabla, pk_col, madre_num, fecha_ia, exclude_pk=exclude_pk
    ):
        msgs.append("ya existe otra inseminación para esta madre en esa fecha.")

    return msgs


def validar_fila_inseminacion_carga(
    cur,
    *,
    linea: int,
    madre_num: int,
    madre_raw: str,
    fecha_ia: date,
) -> list[str]:
    """
    Reglas de IA al guardar desde el formulario masivo.
    Devuelve mensajes con prefijo "Fila N:" o lista vacía.
    """
    err: list[str] = []
    pfx = f"Fila {linea}:"
    for m in mensajes_validacion_inseminacion(
        cur, madre_num, madre_raw, fecha_ia, tabla="inseminacion", pk_col="id"
    ):
        err.append(f"{pfx} {m}")
    return err
