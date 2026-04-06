# -*- coding: utf-8 -*-
"""
Cálculos y validaciones para el módulo de ventas de animales.
"""


def calcular_peso_en_pie(
    peso_res: float,
    rinde: float,
    *,
    modo_estricto: bool = True,
) -> float:
    """
    Estima el peso en pie a partir del peso de la res y el porcentaje de rinde.

    Fórmula: peso_en_pie = peso_res / (rinde / 100)

    Args:
        peso_res: Peso de la res en kg (debe ser > 0).
        rinde: Porcentaje de rinde (ej. 78.8 significa 78,8%).
        modo_estricto: Si True, rinde entre 50 y 100 (matadero típico).
          Si False, 0 < rinde <= 100 (p. ej. rinde = res/frigorífico × 100).

    Returns:
        Peso en pie en kg, redondeado a 2 decimales.

    Raises:
        ValueError: Si los datos no son válidos (mensajes en español, listos para flash).
    """
    try:
        pr = float(peso_res)
    except (TypeError, ValueError):
        raise ValueError("❌ El peso de la res no es un número válido.")

    try:
        r = float(rinde)
    except (TypeError, ValueError):
        raise ValueError("❌ El rinde no es un número válido.")

    if pr <= 0:
        raise ValueError("❌ El peso de la res debe ser mayor que 0.")

    if modo_estricto:
        if r < 50.0 or r > 100.0:
            raise ValueError(
                "❌ El rinde debe estar entre 50% y 100% (valor típico del matadero, ej. 78,8%)."
            )
    else:
        if r <= 0.0 or r > 100.0:
            raise ValueError("❌ El rinde debe ser mayor que 0% y como máximo 100%.")

    return round(pr / (r / 100.0), 2)
