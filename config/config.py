"""
Configuración por entorno (desarrollo vs producción).

Valores fijos van en las clases; secretos y credenciales vienen de variables
de entorno (ver `settings.init_app_config` y `.env.example`).
"""
from __future__ import annotations


class BaseConfig:
    """Opciones comunes recomendadas para Flask."""

    # Flask core (secretos se asignan en init_app_config)
    TESTING = False

    # Errores: nunca exponer tracebacks al cliente en producción
    EXPOSE_INTERNAL_ERRORS = False

    # Cookies de sesión (ajustables con SESSION_COOKIE_* en entorno)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Flask-WTF CSRF (init en app tras SECRET_KEY)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None
    # SSL_STRICT se fija en settings según entorno (validación Referer en HTTPS)
    WTF_CSRF_SSL_STRICT = False

class DevelopmentConfig(BaseConfig):
    """Desarrollo local: errores detallados, cookies sin Secure por defecto."""

    DEBUG = True
    EXPOSE_INTERNAL_ERRORS = True


class ProductionConfig(BaseConfig):
    """Producción: sin debug, sin fugas de trazas al navegador."""

    DEBUG = False
    EXPOSE_INTERNAL_ERRORS = False


def _raw_env_name() -> str:
    import os

    for key in ("FLASK_ENV", "APP_ENV", "AGRICERDOS_ENV"):
        v = os.getenv(key)
        if v and str(v).strip():
            return str(v).strip().lower()
    return "development"


def select_config_class():
    """Elige la clase según FLASK_ENV, APP_ENV o AGRICERDOS_ENV (default: development)."""
    env = _raw_env_name()
    if env in ("production", "prod"):
        return ProductionConfig
    return DevelopmentConfig


def is_production_env() -> bool:
    env = _raw_env_name()
    return env in ("production", "prod")


def get_agricerdos_deployment_tier() -> str:
    """
    Tier canónico para políticas operativas (p. ej. formulación al arranque).

    Prioridad:
    1. ``AGRICERDOS_ENV`` si es un valor reconocido: ``development`` | ``staging``
       | ``production`` (alias ``dev``, ``local``, ``prod``).
    2. Si no aplica el paso 1, el primer match entre ``FLASK_ENV``, ``APP_ENV`` y
       ``AGRICERDOS_ENV``: ``staging``, o ``production``/``prod``.

    Valor por defecto: ``development``.
    """
    import os

    canon = (os.getenv("AGRICERDOS_ENV") or "").strip().lower()
    if canon in ("development", "dev", "local"):
        return "development"
    if canon == "staging":
        return "staging"
    if canon in ("production", "prod"):
        return "production"

    for key in ("FLASK_ENV", "APP_ENV", "AGRICERDOS_ENV"):
        v = (os.getenv(key) or "").strip().lower()
        if v == "staging":
            return "staging"
        if v in ("production", "prod"):
            return "production"
    return "development"
