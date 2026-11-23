# Instancia de 2 días

- Horizonte: **48 h**, desde `2026-03-04` 00:00 UTC.
- Días originales: **wed, thu** (días 3-4 de la semana).
- Flota: los 19 aviones de la rama; sus ventanas de mantenimiento se reubicaron dentro del horizonte conservando la duración original.
- Demanda: solo esos días, recolocada en `mon..tue`; el resto de columnas es cero.
- Frecuencias: `ceil(f_semanal * 2 / 7)`.
- `s_max_seguro` (en `config_prueba.json`): cota superior válida de posiciones por avión para el MILP; se usa en vez de `cota` para que el MIP start de la heurística nunca sea rechazado por tener más vuelos que posiciones.
- Generada por `pruebas_milp/comun/generar_datos_prueba.py`.
