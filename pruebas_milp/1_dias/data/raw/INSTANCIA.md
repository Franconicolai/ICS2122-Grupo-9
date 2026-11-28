# Instancia de 1 días

- Horizonte: **24 h**, desde `2026-03-04` 00:00 UTC.
- Días originales: **wed** (días 3-3 de la semana).
- Flota: los 19 aviones de la rama; sus ventanas de mantenimiento se reubicaron dentro del horizonte conservando la duración original.
- Demanda: solo esos días, recolocada en `mon..mon`; el resto de columnas es cero.
- Frecuencias: `ceil(f_semanal * 1 / 7)`.
- `s_max_seguro` (en `config_prueba.json`): cota superior válida de posiciones por avión para el MILP; se usa en vez de `cota` para que el MIP start de la heurística nunca sea rechazado por tener más vuelos que posiciones.
- Generada por `pruebas_milp/comun/generar_datos_prueba.py`.
- **Ajuste manual:** en `demand_weekly.csv` se dejó `min_weekly_freq = 0` en 14 de los 25 mercados con frecuencia
  (BRU-FRA, EZE-SCL, GRU-MAO, LAX-BOG, LIM-BOG, MAO-GRU, MIA-BRU, MIA-SCL, MIA-VCP, SCL-LIM, SCL-MIA, VCP-BOG,
  VCP-EZE, VCP-SCL). Con `ceil(1 / 7) = 1` se exigía volarlos, pero su ciclo mínimo desde MIA más una ventana de
  mantenimiento (6-12 h, 18 de 19 en MIA) no cabe en 24 h, y la reoptimización por avión salía infactible.
  La demanda de esos mercados se conserva. Volver a correr `generar_datos_prueba.py 1` deshace este ajuste.
