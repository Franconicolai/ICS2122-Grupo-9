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

El MILP exacto en tiempo continuo (~16 M de variables) no cupo en 32 GB. Ahora la prueba mide la pérdida de las
heurísticas con la **cota optimista** ([`../README_cota_optimista.md`](../README_cota_optimista.md)). Las 23
frecuencias se pueden cumplir con la grilla de la heurística (`verificar_frecuencias.py`, DT = 2, 1 y 0,5 h).

Desde la raíz del repositorio, en este orden:

```bash
# 1) heurística (DT 2 h), interchanges y LNS, 6 h
py pruebas_milp/2_dias/ejecutar.py --modelo lns --tiempo-exacto 21600

# 2) cota rápida: solo la relajación lineal de la red optimista de 1 h (7,1 M de variables), hasta 6 h
py pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo cota --dt-cota 1 --relajacion-cota --tiempo-cota 21600

# 3) cota MILP de 1 h: Gurobi ramifica y la cota baja (12 h)
py pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo cota --dt-cota 1 --tiempo-cota 43200

# 4) si la de 1 h cupo con holgura: la de 30 min (14,1 M de variables), más ajustada (12 h)
py pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo cota --dt-cota 0.5 --tiempo-cota 43200
```

Resultados en `resultados/`: `heuristica_dt2/`, `heuristica_dt2_interchange/`, `lns/` y
`cota_optimista_dt<DT>/cota_optimista.json`.

## Atajos útiles

```bash
py pruebas_milp/2_dias/ejecutar.py --solo-heuristica
py pruebas_milp/2_dias/ejecutar.py --solo-milp --estimar          # tamaño de la cota optimista
py pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo exacto --tiempo-exacto 21600
py pruebas_milp/2_dias/ejecutar.py --solo-milp --solo-verificar --modelo sin_transbordos
```

## Qué mirar

`cota_optimista.json` trae `cota_superior_usd`. Con ella:

```
pérdida máxima de la heurística = (cota − margen de heuristica_dt2_interchange) / cota
pérdida máxima del LNS          = (cota − margen de lns) / cota
```

Si la cota dice "no disponible", Gurobi no terminó la raíz en el tiempo dado.
