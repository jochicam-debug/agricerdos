"""
Carga de configuración en app.config, secretos desde entorno y rutas base.

- Usa clases DevelopmentConfig / ProductionConfig (config.config).
- Carga opcionalmente `.env` en la raíz del proyecto (python-dotenv).
- En producción exige SECRET_KEY y PGPASSWORD; evita defaults inseguros.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from flask import Flask

from config.config import select_config_class, is_production_env


def _load_dotenv_if_available(project_root: Path) -> None:
    env_path = project_root / ".env"
    if not env_path.is_file():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path)
    except ImportError:
        print(
            "[AVISO] Archivo .env encontrado pero python-dotenv no esta instalado. "
            "Instalar con: pip install python-dotenv"
        )


def _apply_database_url(app: Flask) -> None:
    """Si DATABASE_URL está definida, sobrescribe PG* (postgresql://...)."""
    raw = (os.getenv("DATABASE_URL") or "").strip()
    if not raw:
        return
    u = urlparse(raw)
    if u.scheme not in ("postgres", "postgresql"):
        print(
            "[AVISO] DATABASE_URL ignorada: usar esquema postgresql://",
            file=sys.stderr,
        )
        return
    if u.hostname:
        app.config["PGHOST"] = u.hostname
    if u.port:
        app.config["PGPORT"] = str(u.port)
    if u.username:
        app.config["PGUSER"] = unquote(u.username)
    if u.password is not None:
        app.config["PGPASSWORD"] = unquote(u.password)
    path = (u.path or "").lstrip("/")
    if path:
        app.config["PGDATABASE"] = path.split("?")[0].split("/")[0]
    app.config["DATABASE_URL_SET"] = True


def init_app_config(app: Flask) -> tuple[Path, Path]:
    """
    Inicializa secretos, PostgreSQL, rutas de datos y flags de entorno.
    Devuelve (project_root, data_dir).
    """
    project_root = Path(__file__).resolve().parent.parent
    _load_dotenv_if_available(project_root)

    config_class = select_config_class()
    app.config.from_object(config_class)
    is_prod = is_production_env()
    app.config["AGRICERDOS_PRODUCTION"] = is_prod

    # Producción: nunca DEBUG en config (Waitress/wsgi no usan app.run, pero herramientas sí leen esto)
    if is_prod:
        app.config["DEBUG"] = False

    # Forzar apagado de DEBUG vía FLASK_DEBUG=0 incluso en DevelopmentConfig
    fd = (os.getenv("FLASK_DEBUG", "") or "").strip().lower()
    if fd in ("0", "false", "no", "off"):
        app.config["DEBUG"] = False

    data_dir = project_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # --- SECRET_KEY ---
    secret_key = os.getenv("SECRET_KEY", "").strip()
    if is_prod:
        if not secret_key:
            print(
                "[ERROR] SECRET_KEY es obligatoria en produccion. "
                "Definila en el entorno o en .env (no commitear).",
                file=sys.stderr,
            )
            raise RuntimeError(
                "SECRET_KEY requerida cuando FLASK_ENV/APP_ENV/AGRICERDOS_ENV=production"
            )
        if len(secret_key) < 16:
            raise RuntimeError(
                "SECRET_KEY demasiado corta: usar al menos 16 caracteres (recomendado 32+)"
            )
    else:
        if not secret_key:
            secret_key = "dev-local-only-definir-SECRET_KEY-en-produccion"
            print("[AVISO] SECRET_KEY no definida; usando valor solo para desarrollo.")

    app.secret_key = secret_key
    app.config["SECRET_KEY"] = secret_key

    # --- PostgreSQL (valores discretos; DATABASE_URL puede sobreescribir) ---
    # Por defecto: instalación local típica (sin Docker). Opcional: docker-compose
    # expone el puerto 5433 — definí PG* o DATABASE_URL en .env.
    app.config["PGHOST"] = os.getenv("PGHOST", "127.0.0.1")
    app.config["PGPORT"] = os.getenv("PGPORT", "5432")
    app.config["PGDATABASE"] = os.getenv("PGDATABASE", "agricerdos")
    app.config["PGUSER"] = os.getenv("PGUSER", "postgres")

    pg_password = os.getenv("PGPASSWORD")
    if is_prod:
        if not pg_password:
            raise RuntimeError("PGPASSWORD es obligatoria en produccion")
        app.config["PGPASSWORD"] = pg_password
    else:
        if pg_password is None:
            app.config["PGPASSWORD"] = ""
            print(
                "[AVISO] PGPASSWORD no definida; usando cadena vacia (solo desarrollo). "
                "Si tu PostgreSQL exige clave, definila en .env."
            )
        else:
            app.config["PGPASSWORD"] = pg_password

    _apply_database_url(app)

    # Etiqueta para pantallas de error / diagnóstico (siempre PostgreSQL en runtime)
    app.config["PG_DISPLAY"] = (
        f"{app.config['PGUSER']}@{app.config['PGHOST']}:"
        f"{app.config['PGPORT']}/{app.config['PGDATABASE']}"
    )

    app.config["EXCEL_PATH"] = str(data_dir / "agricerdos.xlsx")
    app.config["WEATHER_LOCATION"] = os.getenv("WEATHER_LOCATION", "Buenos Aires")

    perfil = (os.getenv("PERFIL_GRANJA") or "").strip()
    app.config["PERFIL_GRANJA"] = perfil or None

    # --- Panel público ---
    public_token = os.getenv("PUBLIC_TOKEN")
    if is_prod:
        if public_token is None or not str(public_token).strip():
            app.config["PUBLIC_TOKEN"] = ""
            print(
                "[AVISO] PUBLIC_TOKEN vacia: URLs /publico sin token o con token vacio quedaran bloqueadas.",
                file=sys.stderr,
            )
        else:
            app.config["PUBLIC_TOKEN"] = str(public_token).strip()
            if app.config["PUBLIC_TOKEN"] == "AGRICERDOS2026":
                print(
                    "[ADVERTENCIA] PUBLIC_TOKEN coincide con el ejemplo; "
                    "generar un token largo y unico en produccion.",
                    file=sys.stderr,
                )
    else:
        if public_token is None:
            print(
                "[AVISO] PUBLIC_TOKEN no definida; usando valor por defecto "
                "(definir en produccion si usa /publico)."
            )
            app.config["PUBLIC_TOKEN"] = "AGRICERDOS2026"
        else:
            app.config["PUBLIC_TOKEN"] = str(public_token).strip()

    # --- Cookies de sesión (HTTPS) ---
    sc_secure = os.getenv("SESSION_COOKIE_SECURE")
    if sc_secure is not None:
        app.config["SESSION_COOKIE_SECURE"] = sc_secure.strip().lower() in ("1", "true", "yes", "on")
    else:
        app.config["SESSION_COOKIE_SECURE"] = is_prod

    # CSRF: validación estricta del Referer solo con HTTPS y cookies Secure
    app.config["WTF_CSRF_SSL_STRICT"] = bool(
        is_prod and app.config.get("SESSION_COOKIE_SECURE", False)
    )

    # Rutas /test_pg, /db_check, /debug_dnp, /probar_alerta_madre, etc.
    diag = (os.getenv("ENABLE_DIAGNOSTIC_ROUTES") or "").strip().lower()
    if diag in ("1", "true", "yes", "on"):
        app.config["ENABLE_DIAGNOSTIC_ROUTES"] = True
    elif diag in ("0", "false", "no", "off"):
        app.config["ENABLE_DIAGNOSTIC_ROUTES"] = False
    else:
        app.config["ENABLE_DIAGNOSTIC_ROUTES"] = not is_prod

    try:
        app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_CONTENT_LENGTH", str(32 * 1024 * 1024)))
    except ValueError:
        app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024

    return project_root, data_dir


__all__ = ["init_app_config"]
