\# Reglas de AgriCerdos para IA



\## Arquitectura

\- No poner SQL dentro de rutas Flask.

\- No poner pandas dentro de rutas Flask.

\- Las rutas deben ser finas: request -> use\_case -> service/domain -> repository.

\- Mantener los endpoints y los nombres de url\_for.

\- No reintroducir SQLite.

\- PostgreSQL es la única base activa.



\## Refactor

\- No hacer cambios cosméticos si no mejoran estructura.

\- Si una ruta tiene mucha lógica, extraerla a services o repositories.

\- Reutilizar helpers existentes antes de duplicar lógica.



\## Calidad

\- No romper templates existentes.

\- Si se toca lógica importante, agregar tests mínimos.

\- Explicar riesgos y pendientes al final.

