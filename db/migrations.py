"""
Definición del **baseline** PostgreSQL (CREATE / ALTER idempotentes).

- **No** se ejecuta automáticamente al arrancar la app Flask.
- Operaciones: ``scripts/apply_baseline_schema.py`` o integración futura en Alembic.
- La app valida esquema en arranque vía ``db.schema_verify`` (solo lectura).
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agricerdos")

# (nombre_para_log, sql_una_sola_sentencia)
_MIGRATIONS: list[tuple[str, str]] = [
    (
        "recordatorios",
        """
        CREATE TABLE IF NOT EXISTS recordatorios (
            id SERIAL PRIMARY KEY,
            dato TEXT NOT NULL,
            fecha DATE NOT NULL,
            hora TIME,
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "lotes",
        """
        CREATE TABLE IF NOT EXISTS lotes (
            id SERIAL PRIMARY KEY,
            farm_id INTEGER NOT NULL,
            nombre TEXT NOT NULL,
            etapa TEXT NOT NULL,
            fecha_entrada DATE NOT NULL,
            cantidad_inicial INTEGER NOT NULL,
            peso_inicial_kg NUMERIC(10,2) NOT NULL,
            fecha_salida DATE,
            cantidad_salida INTEGER,
            peso_final_kg NUMERIC(10,2),
            observaciones TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "lotes_pesadas",
        """
        CREATE TABLE IF NOT EXISTS lotes_pesadas (
            id SERIAL PRIMARY KEY,
            lote_id INTEGER NOT NULL REFERENCES lotes(id) ON DELETE CASCADE,
            fecha DATE NOT NULL,
            peso_prom_kg NUMERIC(10,2) NOT NULL,
            cantidad INTEGER,
            observaciones TEXT
        )
        """,
    ),
    (
        "lotes_consumo",
        """
        CREATE TABLE IF NOT EXISTS lotes_consumo (
            id SERIAL PRIMARY KEY,
            lote_id INTEGER NOT NULL REFERENCES lotes(id) ON DELETE CASCADE,
            fecha_desde DATE NOT NULL,
            fecha_hasta DATE NOT NULL,
            kg_alimento NUMERIC(10,2) NOT NULL,
            observaciones TEXT
        )
        """,
    ),
    (
        "sanidad_vacunaciones",
        """
        CREATE TABLE IF NOT EXISTS sanidad_vacunaciones (
            id              SERIAL PRIMARY KEY,
            farm_id         INTEGER NOT NULL,
            nombre_vacuna   TEXT NOT NULL,
            laboratorio     TEXT,
            etapa           TEXT NOT NULL,
            edad_dias_min   INTEGER,
            edad_dias_max   INTEGER,
            dosis_ml        NUMERIC(6,2),
            via             TEXT,
            frecuencia_dias INTEGER,
            activa          BOOLEAN DEFAULT TRUE,
            observaciones   TEXT
        )
        """,
    ),
    (
        "sanidad_eventos",
        """
        CREATE TABLE IF NOT EXISTS sanidad_eventos (
            id                SERIAL PRIMARY KEY,
            farm_id           INTEGER NOT NULL,
            fecha             DATE NOT NULL,
            tipo              TEXT NOT NULL,
            etapa             TEXT NOT NULL,
            cantidad_animales INTEGER,
            vacunacion_id     INTEGER REFERENCES sanidad_vacunaciones(id) ON DELETE SET NULL,
            producto          TEXT,
            dosis_ml          NUMERIC(6,2),
            via               TEXT,
            dias_retiro       INTEGER DEFAULT 0,
            diagnostico       TEXT,
            veterinario       TEXT,
            costo             NUMERIC(12,2),
            lote_id           INTEGER,
            observaciones     TEXT,
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "sanidad_plan_vacunacion",
        """
        CREATE TABLE IF NOT EXISTS sanidad_plan_vacunacion (
            id               SERIAL PRIMARY KEY,
            farm_id          INTEGER NOT NULL,
            vacunacion_id    INTEGER NOT NULL REFERENCES sanidad_vacunaciones(id) ON DELETE CASCADE,
            fecha_programada DATE NOT NULL,
            etapa            TEXT NOT NULL,
            completada       BOOLEAN DEFAULT FALSE,
            fecha_completada DATE,
            observaciones    TEXT
        )
        """,
    ),
    (
        "sanidad_analisis",
        """
        CREATE TABLE IF NOT EXISTS sanidad_analisis (
            id                   SERIAL PRIMARY KEY,
            farm_id              INTEGER NOT NULL,
            tipo_analisis        TEXT NOT NULL,
            nombre_personalizado TEXT,
            fecha_carga          DATE NOT NULL DEFAULT CURRENT_DATE,
            fecha_programada     DATE NOT NULL,
            fecha_realizada      DATE,
            fecha_vencimiento    DATE,
            laboratorio          TEXT,
            n_muestras           INTEGER,
            etapa                TEXT NOT NULL,
            resultado            TEXT,
            n_positivos          INTEGER DEFAULT 0,
            nro_protocolo      TEXT,
            veterinario          TEXT,
            costo                NUMERIC(12,2),
            requiere_repeticion  BOOLEAN DEFAULT FALSE,
            regulacion_dias      INTEGER,
            archivo_resultado    TEXT,
            observaciones        TEXT,
            created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "sanidad_plan_analisis",
        """
        CREATE TABLE IF NOT EXISTS sanidad_plan_analisis (
            id              SERIAL PRIMARY KEY,
            farm_id         INTEGER NOT NULL,
            tipo_analisis   TEXT NOT NULL,
            frecuencia_dias INTEGER NOT NULL,
            mes_preferido   INTEGER,
            etapa           TEXT NOT NULL,
            activo          BOOLEAN DEFAULT TRUE,
            observaciones   TEXT
        )
        """,
    ),
    (
        "plan_reposicion",
        """
        CREATE TABLE IF NOT EXISTS plan_reposicion (
            id SERIAL PRIMARY KEY,
            fecha_iso TEXT,
            anio INTEGER,
            mes INTEGER,
            plantel_actual INTEGER,
            plantel_obj_ingresado INTEGER,
            objetivo_nuevas_madres INTEGER,
            plantel_obj_efectivo INTEGER,
            tasa_anual_pct INTEGER,
            rep_prog_mensual_sobre_obj_efectivo INTEGER,
            bajas_imprevistas INTEGER,
            descartes_programados INTEGER,
            ingresos_planificados INTEGER,
            expansion_mes_actual_28s INTEGER,
            rep_total_mes INTEGER,
            nota TEXT
        )
        """,
    ),
    (
        "config_alertas",
        """
        CREATE TABLE IF NOT EXISTS config_alertas (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            numero_whatsapp TEXT
        )
        """,
    ),
    (
        "alertas",
        """
        CREATE TABLE IF NOT EXISTS alertas (
            id SERIAL PRIMARY KEY,
            alerta TEXT,
            descripcion TEXT,
            hoja TEXT,
            columna_fecha TEXT,
            dias_antes INTEGER,
            mensaje TEXT
        )
        """,
    ),
    (
        "alertas_whatsapp_log",
        """
        CREATE TABLE IF NOT EXISTS alertas_whatsapp_log (
            id BIGSERIAL PRIMARY KEY,
            alerta_fila_id INTEGER NOT NULL REFERENCES alertas(id) ON DELETE CASCADE,
            dedupe_key TEXT NOT NULL,
            fecha_evento DATE NOT NULL,
            enviado_en TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (alerta_fila_id, dedupe_key, fecha_evento)
        )
        """,
    ),
    (
        "poblacion_movimientos",
        """
        CREATE TABLE IF NOT EXISTS poblacion_movimientos (
            id SERIAL PRIMARY KEY,
            fecha TIMESTAMP NOT NULL,
            etapa VARCHAR(50) NOT NULL,
            tipo VARCHAR(50) NOT NULL,
            cantidad INTEGER NOT NULL,
            observacion TEXT,
            usuario VARCHAR(100)
        )
        """,
    ),
    (
        "historial_promedios_destete_recria",
        """
        CREATE TABLE IF NOT EXISTS historial_promedios_destete_recria (
            id BIGSERIAL PRIMARY KEY,
            guardado_at TIMESTAMP DEFAULT NOW(),
            n_sem_dest INT,
            n_sem_rec INT,
            n_mes_dest INT,
            n_mes_rec INT,
            prom_dest_sem DOUBLE PRECISION,
            prom_rec_sem DOUBLE PRECISION,
            diff_sem DOUBLE PRECISION,
            pct_sem DOUBLE PRECISION,
            prom_dest_mes DOUBLE PRECISION,
            prom_rec_mes DOUBLE PRECISION,
            diff_mes DOUBLE PRECISION,
            pct_mes DOUBLE PRECISION
        )
        """,
    ),
    (
        "idx_hist_prom_dr_fecha",
        """
        CREATE INDEX IF NOT EXISTS idx_hist_prom_dr_fecha
        ON historial_promedios_destete_recria (guardado_at DESC)
        """,
    ),
    (
        "costos_capon_consumo",
        """
        CREATE TABLE IF NOT EXISTS costos_capon_consumo (
            alimento TEXT PRIMARY KEY,
            consumo_kg NUMERIC(12,4) DEFAULT 0,
            precio_kg NUMERIC(12,4)
        )
        """,
    ),
    (
        "costos_capon_mensual",
        """
        CREATE TABLE IF NOT EXISTS costos_capon_mensual (
            id SERIAL PRIMARY KEY,
            periodo VARCHAR(7) NOT NULL UNIQUE,
            poblacion_promedio_engorde NUMERIC(12,2) DEFAULT 0,
            meses_promedio_engorde NUMERIC(6,2) DEFAULT 5,
            sueldos NUMERIC(14,2) DEFAULT 0,
            energia NUMERIC(14,2) DEFAULT 0,
            sanidad NUMERIC(14,2) DEFAULT 0,
            mantenimiento NUMERIC(14,2) DEFAULT 0,
            combustible NUMERIC(14,2) DEFAULT 0,
            reposicion_madres NUMERIC(14,2) DEFAULT 0,
            reposicion_padrillo NUMERIC(14,2) DEFAULT 0,
            otros_gastos NUMERIC(14,2) DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "terminacion",
        """
        CREATE TABLE IF NOT EXISTS terminacion (
            id SERIAL PRIMARY KEY,
            fecha DATE NOT NULL,
            cantidad INTEGER NOT NULL,
            peso_tropa NUMERIC NOT NULL,
            pistas TEXT NOT NULL,
            observaciones TEXT
        )
        """,
    ),
    (
        "extracciones_semen",
        """
        CREATE TABLE IF NOT EXISTS extracciones_semen (
            id SERIAL PRIMARY KEY,
            fecha DATE NOT NULL,
            padrillo TEXT NOT NULL,
            cantidad_extraida NUMERIC(12, 2),
            dosis INTEGER,
            observaciones TEXT,
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "catalogo_padrillos",
        """
        CREATE TABLE IF NOT EXISTS catalogo_padrillos (
            id SERIAL PRIMARY KEY,
            codigo TEXT NOT NULL UNIQUE,
            nombre TEXT,
            raza TEXT,
            observaciones TEXT,
            activo BOOLEAN DEFAULT TRUE,
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ),
    (
        "precios",
        """
        CREATE TABLE IF NOT EXISTS precios (
            insumo TEXT PRIMARY KEY,
            precio_kg NUMERIC(14, 4) NOT NULL DEFAULT 0,
            etiqueta TEXT,
            iva_105 BOOLEAN DEFAULT FALSE,
            iva_21 BOOLEAN DEFAULT FALSE
        )
        """,
    ),
    (
        "formula_matrix_meta",
        """
        CREATE TABLE IF NOT EXISTS formula_matrix_meta (
            singleton SMALLINT PRIMARY KEY CHECK (singleton = 1),
            column_keys TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[]
        )
        """,
    ),
    (
        "formula_rows",
        """
        CREATE TABLE IF NOT EXISTS formula_rows (
            id SERIAL PRIMARY KEY,
            orden INTEGER NOT NULL,
            etapa TEXT NOT NULL,
            cells JSONB NOT NULL DEFAULT '{}'::jsonb
        )
        """,
    ),
    (
        "idx_formula_rows_orden",
        """
        CREATE INDEX IF NOT EXISTS idx_formula_rows_orden ON formula_rows (orden ASC)
        """,
    ),
]

# Parches idempotentes extraídos de rutas (antes en runtime). Ejecutar solo vía apply_baseline_migrations.
_SCHEMA_ALTER_PATCHES: list[tuple[str, str]] = [
    (
        "alertas_columnas_ui",
        "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS hora_envio TIME",
    ),
    ("alertas_modo", "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS modo TEXT DEFAULT 'tabla'"),
    (
        "alertas_tabla_origen",
        "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS tabla_origen TEXT",
    ),
    (
        "alertas_columna_etiqueta",
        "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS columna_etiqueta TEXT",
    ),
    ("alertas_fecha_fija", "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS fecha_fija DATE"),
    (
        "alertas_etiqueta_recordatorio",
        "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS etiqueta_recordatorio TEXT",
    ),
    (
        "alertas_observaciones",
        "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS observaciones TEXT",
    ),
    (
        "alertas_numero_whatsapp_alerta",
        "ALTER TABLE alertas ADD COLUMN IF NOT EXISTS numero_whatsapp_alerta TEXT",
    ),
    ("ventas_tipo_venta", "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS tipo_venta TEXT"),
    (
        "ventas_peso_criadero",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS peso_criadero DOUBLE PRECISION",
    ),
    (
        "ventas_peso_matadero",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS peso_matadero DOUBLE PRECISION",
    ),
    (
        "ventas_peso_frigorifico",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS peso_frigorifico DOUBLE PRECISION",
    ),
    ("ventas_peso_res", "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS peso_res DOUBLE PRECISION"),
    ("ventas_rinde", "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS rinde DOUBLE PRECISION"),
    (
        "ventas_peso_en_pie",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS peso_en_pie DOUBLE PRECISION",
    ),
    (
        "ventas_peso_promedio",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS peso_promedio DOUBLE PRECISION",
    ),
    (
        "ventas_observaciones",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS observaciones TEXT",
    ),
    ("ventas_precio", "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS precio DOUBLE PRECISION"),
    ("ventas_iva", "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS iva DOUBLE PRECISION"),
    (
        "ventas_numero_factura",
        "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS numero_factura TEXT",
    ),
    ("ventas_remito", "ALTER TABLE ventas ADD COLUMN IF NOT EXISTS remito TEXT"),
    (
        "costos_capon_consumo_precio_kg",
        "ALTER TABLE costos_capon_consumo ADD COLUMN IF NOT EXISTS precio_kg NUMERIC(12,4)",
    ),
    (
        "costos_capon_consumo_iva_pct",
        "ALTER TABLE costos_capon_consumo ADD COLUMN IF NOT EXISTS iva_pct NUMERIC(5,2) DEFAULT NULL",
    ),
    (
        "costos_capon_mensual_reposicion_madres",
        "ALTER TABLE costos_capon_mensual ADD COLUMN IF NOT EXISTS reposicion_madres NUMERIC(14,2) DEFAULT 0",
    ),
    (
        "costos_capon_mensual_reposicion_padrillo",
        "ALTER TABLE costos_capon_mensual ADD COLUMN IF NOT EXISTS reposicion_padrillo NUMERIC(14,2) DEFAULT 0",
    ),
    (
        "costos_capon_mensual_otros_gastos",
        "ALTER TABLE costos_capon_mensual ADD COLUMN IF NOT EXISTS otros_gastos NUMERIC(14,2) DEFAULT 0",
    ),
    (
        "precios_insumo_legacy",
        "ALTER TABLE precios ADD COLUMN IF NOT EXISTS insumo TEXT",
    ),
    (
        "precios_etiqueta",
        "ALTER TABLE precios ADD COLUMN IF NOT EXISTS etiqueta TEXT",
    ),
    (
        "precios_precio_kg",
        "ALTER TABLE precios ADD COLUMN IF NOT EXISTS precio_kg NUMERIC(14,4) DEFAULT 0",
    ),
    (
        "precios_iva_105",
        "ALTER TABLE precios ADD COLUMN IF NOT EXISTS iva_105 BOOLEAN DEFAULT FALSE",
    ),
    (
        "precios_iva_21",
        "ALTER TABLE precios ADD COLUMN IF NOT EXISTS iva_21 BOOLEAN DEFAULT FALSE",
    ),
]


def apply_baseline_migrations(conn) -> None:
    """
    Aplica todo el baseline + parches (DDL idempotente). Solo scripts / operador.
    Hace commit al finalizar.
    """
    cur = conn.cursor()
    try:
        for name, sql in _MIGRATIONS:
            cur.execute(sql)
            sql_u = sql.upper().replace("\n", " ")
            if "CREATE TABLE" in sql_u:
                logger.info("[BASELINE] tabla %s", name)
            elif "CREATE INDEX" in sql_u:
                logger.info("[BASELINE] índice %s", name)
            else:
                logger.info("[BASELINE] %s", name)
        for name, sql in _SCHEMA_ALTER_PATCHES:
            cur.execute(sql)
            logger.info("[BASELINE] patch %s", name)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
