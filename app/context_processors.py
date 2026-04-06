"""Context processors: solo ensamblaje de datos para plantillas (sin SQL de dominio)."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from flask import request, url_for

logger = logging.getLogger("agricerdos")


def register_context_processors(app) -> None:
    @app.context_processor
    def inyectar_alertas_recientes():
        try:
            path = Path(__file__).resolve().parent.parent / "data" / "logs" / "alertas_enviadas.csv"
            if path.is_file():
                df = pd.read_csv(str(path))
                df["fecha_envio"] = pd.to_datetime(df["fecha_envio"], errors="coerce")
                limite = datetime.now() - timedelta(days=30)
                recientes = df[df["fecha_envio"] >= limite]
                return {"hay_alertas": not recientes.empty}
        except Exception as e:
            logger.warning("Error leyendo log de alertas: %s", e)
        return {"hay_alertas": False}

    @app.context_processor
    def inyectar_globales():
        """Inyecta variables globales para las plantillas."""
        d = {"weather_location": app.config.get("WEATHER_LOCATION", "Buenos Aires")}
        pdf_filenames = {
            "indicadores": "indicadores.pdf",
            "nacimientos.nacimientos_informe_pdf": "informe_nacimientos.pdf",
            "finanzas.historial_ingresos_egresos": "historial_ingresos_egresos.pdf",
            "alimentacion.elaboraciones": "historial_elaboraciones.pdf",
            "alimentacion.costos_alimentacion": "costos_alimentacion.pdf",
            "nutricion.costos_capon": "costo_capon.pdf",
        }
        endpoint_pdf = {
            "indicadores": ("reportes.indicadores_pdf", {}),
            "nacimientos.nacimientos_informe_pdf": ("nacimientos.nacimientos_informe_pdf", {}),
            "finanzas.historial_ingresos_egresos": (
                "finanzas.exportar_pdf_historial_ingresos_egresos",
                {},
            ),
            "alimentacion.elaboraciones": ("reportes.exportar_pdf_elaboraciones", {}),
            "alimentacion.costos_alimentacion": ("reportes.exportar_pdf_costos", {}),
            "nutricion.costos_capon": ("reportes.costos_capon_pdf", {}),
        }
        ep = request.endpoint if request else None
        if ep and ep in endpoint_pdf:
            route_name, kwargs = endpoint_pdf[ep]
            if request and request.args:
                for k in ("semana", "anio", "ano", "mes_inicio", "mes_fin"):
                    v = request.args.get(k)
                    if v:
                        kwargs[k] = v
            if ep == "nacimientos.nacimientos_informe_pdf":
                kwargs["dl"] = 1
            d["pdf_download_url"] = url_for(route_name, **kwargs)
            d["pdf_download_filename"] = pdf_filenames.get(ep, "informe.pdf")
        else:
            d["pdf_download_url"] = None
            d["pdf_download_filename"] = "informe.pdf"
        return d
