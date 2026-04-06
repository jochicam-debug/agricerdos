# Recomendaciones para comercializar Agricerdos

## Situación actual
- La app usa **PostgreSQL** (requiere instalar y mantener un servidor de base de datos)
- Docker simplifica el despliegue pero no todos los clientes lo tienen o quieren usarlo

---

## Opción recomendada: SQLite para instalación simple

### Ventajas
- **Cero configuración**: Un archivo `.db` en la carpeta de datos
- **No requiere servidor**: No hay que instalar PostgreSQL ni Docker
- **Portable**: Podés copiar la carpeta completa a otro PC y sigue funcionando
- **Ideal para criaderos chicos/medianos**: 1 a 5 usuarios simultáneos sin problema
- **Backups triviales**: Copiar el archivo `agricerdos.db`

### Desventajas
- Menos rendimiento con muchos usuarios concurrentes (10+)
- No tiene replicación ni alta disponibilidad (no suele hacer falta en criaderos)

### Implementación
1. Crear una **capa de abstracción** de base de datos que soporte PostgreSQL y SQLite
2. En el primer arranque, si no hay config de PostgreSQL, usar SQLite por defecto
3. Migrar el esquema de PostgreSQL a SQLite (las tablas son compatibles en gran parte, con pequeñas diferencias de sintaxis)
4. Ya tenés `migrar_datos.py` y código en `migraciones/` que usaba SQLite → se puede reutilizar

---

## Opción 2: Instalador con PostgreSQL embebido

### Ventajas
- Mantiene PostgreSQL (mejor para muchos usuarios)
- Un solo instalador hace todo

### Desventajas
- Instalador más pesado (~150–200 MB)
- Más complejo de mantener
- PostgreSQL como servicio puede dar problemas en algunos Windows

### Herramientas
- **EnterpriseDB**: instala PostgreSQL silenciosamente junto con tu app
- **Inno Setup** o **NSIS**: crear instalador que ejecute postgresql-setup + tu app

---

## Opción 3: Empaquetar como .exe con Python embebido

### Ventajas
- El cliente no instala Python
- Doble clic y arranca
- Aspecto de “programa profesional”

### Herramientas
- **PyInstaller** o **Nuitka**: generan .exe desde tu código Python
- La base sería SQLite (incluida en el paquete) o un PostgreSQL portable

### Flujo típico
```
Agricerdos/
├── agricerdos.exe        (tu app empaquetada)
├── data/
│   └── agricerdos.db    (SQLite, se crea automático)
└── agricerdos.ini       (configuración)
```

---

## Opción 4: Modelo SaaS (hosting en la nube)

### Ventajas
- **Nada que instalar** para el cliente
- Acceso desde cualquier dispositivo con internet
- Vos controlás actualizaciones y backups
- Cobro por suscripción mensual

### Desventajas
- Requiere servidor (VPS, AWS, etc.) y mantenimiento
- El cliente depende de tu infraestructura

---

## Plan sugerido por etapas

### Fase 1 (corto plazo, 2–4 semanas)
1. Implementar **soporte SQLite** además de PostgreSQL
2. Detección automática: si existe PostgreSQL configurado → usarlo; si no → SQLite
3. Probar que todo funcione con SQLite
4. Distribuir como **carpeta ZIP**: Python + dependencias + script de inicio
5. Documentar requisitos: Windows 10/11, Python 3.11 (o incluir Python embebido)

### Fase 2 (mediano plazo)
1. Empaquetar con **PyInstaller** para generar `agricerdos.exe`
2. Crear instalador con **Inno Setup** que instale en Program Files y cree acceso directo
3. Incluir un PDF de manual de usuario

### Fase 3 (opcional, si hay demanda)
1. Ofrecer **versión cloud** para quienes prefieran no instalar nada
2. Mantener versión desktop (SQLite) para uso offline

---

## Costos orientativos

| Opción | Costo desarrollo | Costo por cliente |
|--------|------------------|-------------------|
| SQLite + carpeta ZIP | Bajo | $0 |
| .exe con PyInstaller | Medio | $0 |
| Instalador profesional | Medio-alto | $0 |
| SaaS (cloud) | Alto + mensual | ~$5–20/mes servidor |

---

## Recomendación final

**Priorizar la Opción 1 (SQLite)** porque:

1. La mayoría de criaderos son 1–3 usuarios
2. Instalación muy simple: “Descomprimí la carpeta y ejecutá iniciar.bat”
3. Podés ofrecer luego migración a PostgreSQL para criaderos más grandes
4. Ya tenés migraciones SQLite↔PostgreSQL que se pueden aprovechar

Si querés, el siguiente paso es definir el plan técnico para agregar soporte SQLite sin tocar lo que ya tenés funcionando con PostgreSQL.
