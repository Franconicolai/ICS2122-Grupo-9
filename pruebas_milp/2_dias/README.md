# Prueba de 2 días (miércoles + jueves)

Instancia lista para correr **primero**. Toma los días 3 y 4 de la semana original (2026-03-04 y 2026-03-05) como un
horizonte cíclico de 48 h.

## Datos

- `data/raw/`: 11 archivos con `RAW` ya apuntando aquí desde el runner.
- Demanda: 69 commodities `(origen, destino, día)` y 3.770,8 t.
- Frecuencias: 25 mercados con frecuencia mínima; la máxima pasa de 6 a 2 (`ceil(6·2/7)`).
- Mantenimiento: los 19 aviones, reubicados dentro de las 48 h con su duración original (6-12 h).
- `config_prueba.json`: `s_max_seguro = 28`.

## Correr

Desde la raíz del repositorio:

```bash
py pruebas_milp/2_dias/ejecutar.py
```

Con todo por defecto hace, en orden:

1. heurística de tres pasos con `DT=2`, `TLIM=1800`, `TLIM_OP=420`;
2. interchanges con borde flexible sobre esa corrida;
3. MILP integrado sin transbordos internos, 2 h;
4. MILP exacto con transbordos e interchanges, todos los aviones libres, 12 h, NoRel 1.800 s, `--forzar`.

Resultados en `resultados/`: `heuristica_dt2/`, `heuristica_dt2_interchange/`, `milp_sin_transbordos/` y
`milp_exacto/`.

## Atajos útiles

```bash
py pruebas_milp/2_dias/ejecutar.py --solo-heuristica
py pruebas_milp/2_dias/ejecutar.py --estimar
py pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo exacto --tiempo-exacto 21600
py pruebas_milp/2_dias/ejecutar.py --solo-milp --solo-verificar --modelo sin_transbordos
```

## Qué mirar

Compare `indicadores_kpi.json` de `heuristica_dt2_interchange` contra el de `milp_exacto`. Ambos usan los mismos
vuelos de partida, demanda, frecuencias y mantenimiento; la diferencia de margen es la mejora atribuible al MILP.
