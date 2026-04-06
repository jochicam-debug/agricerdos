# Seguridad y configuración de producción (AgriCerdos)

## Auditoría resumida

| Área | Riesgo / estado | Acción tomada |
|------|-----------------|---------------|
| **SECRET_KEY** | Default débil en dev; producción sin clave era posible con valor fijo | Producción **exige** `SECRET_KEY` (error al arrancar si falta). Dev mantiene fallback con aviso. |
| **Credenciales DB** | `PGPASSWORD` default `1234` en código | Solo en **development**; en **production** es obligatoria vía entorno. |
| **PUBLIC_TOKEN** | Token predecible `AGRICERDOS2026` | Dev: aviso; prod: advertencia si sigue siendo el ejemplo; token vacío deshabilita `/publico`. |
| **Sesiones** | Cookies sin política explícita | `SESSION_COOKIE_HTTPONLY`, `SameSite=Lax`; `Secure` en prod por defecto (override con `SESSION_COOKIE_SECURE`). |
| **Validación de formularios** | Login sin límite de email; **open redirect** en `next=` | Email vacío/largo rechazado; `next` solo como ruta reloca segura (`utils.security.safe_redirect_target`). |
| **Manejo de errores** | 500 y rutas mostraban traceback o mensajes al cliente | Con `EXPOSE_INTERNAL_ERRORS=False` (producción) respuestas genéricas; trace solo en logs. IA JSON sin `trace` en prod. |
| **Variables de entorno** | Valores dispersos | Centralizados en `config/settings.py` + clases `DevelopmentConfig` / `ProductionConfig`; `.env.example` documentado. |
| **CSRF** | Formularios y fetch POST sin token | **Flask-WTF** (`CSRFProtect`): token en sesión; formularios vía meta + script en `base.html` y campo explícito en `login.html`; cabecera `X-CSRFToken` en `formulas.html`, `ia.html`, `ia_llama.html`. |
| **Rutas de diagnóstico** | Exposición de DB / pruebas | `/test_pg`, `/db_check` (blueprint `health`), `/debug_dnp`, `/probar_alerta_madre`: en producción **404** salvo `ENABLE_DIAGNOSTIC_ROUTES=1`. |

## Archivos relevantes

- `config/config.py` — clases de configuración por entorno.
- `config/settings.py` — lectura de `os.environ`, `.env`, `DATABASE_URL` opcional, `ENABLE_DIAGNOSTIC_ROUTES`, validaciones de producción.
- `.env.example` — plantilla (copiar a `.env`, no commitear secretos).
- `utils/security.py` — utilidades (p. ej. redirección segura).
- `utils/diagnostics.py` — comprobación de rutas de diagnóstico.
- `extensions/csrf_ext.py` — `CSRFProtect` global.
- `run_waitress.py` — arranque producción con Waitress (sin `app.run` debug).

## Arranque en producción

1. Copiar `.env.example` → `.env` o definir variables en el sistema / orquestador.
2. `FLASK_ENV=production` **o** `AGRICERDOS_ENV=production`.
3. Definir **SECRET_KEY**, **PGPASSWORD**, y un **PUBLIC_TOKEN** fuerte si usás `/publico`.
4. Servir detrás de **HTTPS** y dejar `SESSION_COOKIE_SECURE=true` (por defecto en prod).
5. Si solo hay HTTP en LAN, poner `SESSION_COOKIE_SECURE=false` y entender el riesgo en redes compartidas.
6. Usar **`run_waitress.py`** o `wsgi:application` + Waitress con `FLASK_DEBUG=0`.

## CSRF (Flask-WTF)

- **Sin exenciones** salvo comentario en `extensions/csrf_ext.py`: el panel público solo usa **GET**.
- Error de token: redirección a login o dashboard con *flash* (ver `handle_csrf_error` en `app.py`).
- **Logout** sigue siendo **GET** (`/logout`): conviene no enlazarlo desde sitios externos; idealmente migrar a POST en el futuro.

## Rutas de diagnóstico

- Por defecto: **habilitadas en desarrollo**, **deshabilitadas (404) en producción**.
- Para habilitar en un servidor de producción (solo temporalmente): `ENABLE_DIAGNOSTIC_ROUTES=1`.
