# Panel Público AgriCerdos - Instalación

Panel de **visualización solo lectura** para compartir indicadores por WhatsApp.
Acceso mediante token en la URL. Compatible con Cloudflare Tunnel.

## 1. Estructura creada

```
routes/
  __init__.py
  public_routes.py      # Blueprint con rutas /publico/*

templates/public/
  base_public.html     # Template base (sin sidebar, sin menú admin)
  dashboard_public.html
  nacimientos_public.html
  inseminaciones_public.html
  terminacion_public.html

static/css/
  public.css           # Estilos responsive para móvil

config.example.py      # Ejemplo de token
```

## 2. Configuración del token

El token se configura en `app.py` o por variable de entorno:

```python
# En app.py ya está:
app.config["PUBLIC_TOKEN"] = os.getenv("PUBLIC_TOKEN", "AGRICERDOS2026")
```

**Cambiar el token en producción:**

- Opción A: Variable de entorno  
  `set PUBLIC_TOKEN=mi_token_secreto_2026` (Windows)  
  `export PUBLIC_TOKEN=mi_token_secreto_2026` (Linux/Mac)

- Opción B: Editar `app.py` línea de `PUBLIC_TOKEN`

## 3. Rutas disponibles

Todas requieren `?token=TU_TOKEN`:

| Ruta | Descripción |
|------|-------------|
| `/publico` | Redirige al dashboard |
| `/publico/dashboard` | Indicadores principales, KPIs, gráficos |
| `/publico/nacimientos` | Indicadores de nacimientos |
| `/publico/inseminaciones` | Indicadores de inseminación |
| `/publico/terminacion` | Indicadores relacionados |

**Ejemplo de enlace:**
```
http://localhost:5000/publico/dashboard?token=AGRICERDOS2026
```

## 4. Cloudflare Tunnel

Para exponer el panel a internet y compartirlo por WhatsApp:

1. Instalar Cloudflare Tunnel (cloudflared)
2. Crear un túnel que apunte al puerto local de AgriCerdos (ej: 5000)
3. Obtener una URL pública (ej: `agricerdos.tu-dominio.com`)
4. Compartir el enlace con el token:
   ```
   https://agricerdos.tu-dominio.com/publico/dashboard?token=AGRICERDOS2026
   ```

**Importante:** Quien tenga el link podrá ver los datos. No compartas el token por canales inseguros. Cambia el token periódicamente si es necesario.

## 5. Seguridad

- Solo método GET aceptado (POST/PUT/DELETE → 405)
- Token obligatorio (sin token o inválido → 403)
- Sin formularios ni botones de edición
- Sin rutas internas expuestas
- Errores sin stack trace al usuario

## 6. Probar localmente

1. Iniciar AgriCerdos
2. Abrir: `http://127.0.0.1:5000/publico/dashboard?token=AGRICERDOS2026`
3. Probar en el celular ( misma red WiFi que la PC )
