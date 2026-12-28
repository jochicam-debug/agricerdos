"""Tests unitarios — IA omitida al registrar partos."""
from __future__ import annotations

from datetime import date

import pytest

from services.nacimientos import ia_omitida as ia_om


def test_fecha_ia_estimada_114_dias():
    fp = date(2024, 6, 15)
    assert ia_om.fecha_ia_estimada_desde_parto(fp) == date(2024, 2, 22)


def test_ia_cubre_parto_ventana():
    fp = date(2024, 6, 15)
    ia_ok = date(2024, 2, 22)
    assert ia_om.ia_cubre_parto(ia_ok, fp) is True
    ia_muy_temprana = date(2023, 12, 1)
    assert ia_om.ia_cubre_parto(ia_muy_temprana, fp) is False


def test_idempotency_key_estable():
    k1 = ia_om.build_idempotency_key(
        madre_key="4838",
        fecha_parto=date(2024, 5, 1),
        opcion="B",
        fecha_ia=date(2024, 1, 8),
        inseminacion_id=None,
        nacimiento_id="evt-1",
    )
    k2 = ia_om.build_idempotency_key(
        madre_key="4838",
        fecha_parto=date(2024, 5, 1),
        opcion="B",
        fecha_ia=date(2024, 1, 8),
        inseminacion_id=None,
        nacimiento_id="evt-1",
    )
    assert k1 == k2
    k3 = ia_om.build_idempotency_key(
        madre_key="4838",
        fecha_parto=date(2024, 5, 1),
        opcion="B",
        fecha_ia=date(2024, 1, 8),
        inseminacion_id=None,
        nacimiento_id="evt-2",
    )
    assert k1 != k3


def test_resolver_fecha_ia_confirmada_fuera_ventana():
    fp = date(2024, 6, 15)
    assert ia_om.resolver_fecha_ia_confirmada("2023-01-01", fp) is None
    assert ia_om.resolver_fecha_ia_confirmada("2024-02-20", fp) is not None


def test_parse_resolucion_form():
    form = {
        "ia_res_3_opcion": "B",
        "ia_res_3_fecha_ia": "2024-01-01",
        "ia_res_3_ia_id": "99",
        "ia_res_3_justificacion": "Olvido carga IA",
    }
    r = ia_om.parse_resolucion_form(form, 3)
    assert r["opcion"] == "B"
    assert r["inseminacion_id"] == "99"
    assert "Olvido" in r["justificacion"]


def test_madre_4838_key():
    """Caso de laboratorio citado por el usuario."""
    from utils.repro_normalization import normalizar_madre_key

    assert normalizar_madre_key("4838") == "4838"
    assert ia_om.madre_num_desde_key("4838") == 4838