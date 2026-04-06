# AgriCerdos — Manual de usuario y guía operativa

**Versión documentación:** marzo 2026 (contenido alineado al menú en `templates/base.html` y rutas en `app.py` / blueprints).

Este archivo Markdown resume la **estructura** y sirve para exportar a Word/PDF con Pandoc. El texto **completo** (tablas “qué lee / qué calcula”, figuras y checklist) está en la aplicación:

- **Ruta web:** `/manual-usuario`
- **Plantillas fuente:** `templates/manual_usuario.html` + `templates/manual/_part01.html` … `_part06.html`
- **Capturas reales:** `static/manual/screenshots/*.png` (ver `README_CAPTURAS.md` en esa carpeta)

## Exportar a PDF

1. Abrí el manual en el navegador autenticado: `https://tu-servidor/manual-usuario`
2. **Imprimir → Guardar como PDF** (recomendado: márgenes normales, gráficos de fondo activados).
3. Opcional: Pandoc sobre HTML guardado desde el navegador.

## Estructura del manual (22 bloques)

1. Portada  
2. Introducción  
3. Visión general del sistema (relación entre módulos)  
4. Menú y navegación (dashboard, sidebar, captura de menú abierto)  
5. **Sistema:** dashboard, mapa diagnóstico, manual, backup, PDF, calculadora, recordatorios, cierre servidor, **indicadores** (/indicadores, /indicadores_evolucion), IA, vista pública  
6. **Nacimientos:** eventos, estadísticas, estadísticas dinámicas, peso lechones, informe PDF  
7. **Inseminación:** registro, padrillos, listado, estadísticas, madres maternidad, informe, auditoría preñez  
8. **Madres:** listado/ficha, DNP, días caídos, producción por genética, reposición, maternidad  
9. **Destete / Recría / Terminación:** registro y estadísticas cada uno; seguimiento DRT  
10. **Sanidad:** panel, eventos, vacunas, plan vacunación, análisis, plan recurrente  
11. **Lotes:** lista, nuevo, detalle (pesadas, consumo, gráfico Chart.js)  
12. **Población:** stock, mortalidad (gráfico PNG), historial  
13. **Costo capón:** pantalla principal + gastos fijos  
14. **Alimentación:** fórmulas, precios, nutrición, elaboraciones, historial, stock, consumido, costos, alimentos  
15. **Finanzas:** ventas animales + estadísticas, ventas, ingresos/egresos, finanzas  
16. **Alertas:** programar, enviadas  
17. **Objetivos:** ver, editar, producción  
18. Flujos operativos recomendados  
19. Interpretación de indicadores y gráficos  
20. Errores frecuentes y buenas prácticas  
21. Glosario (términos usados en código/pantallas)  
22. Anexo técnico básico + **checklist de 65 nombres de archivo PNG**

## Imágenes

No hay capturas en el repositorio por defecto. Cada apartado espera un PNG con nombre fijo; si falta, el manual muestra el recuadro amarillo con instrucciones.

## Menú lateral — cobertura

Todas las entradas de los dropdowns en `base.html` tienen apartado en `_part02` a `_part05`, más Sistema e Indicadores en `_part01`.

---

*Para modificar el manual, editá los parciales en `templates/manual/` y recargá `/manual-usuario`.*
