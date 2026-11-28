# Prueba de 1 día (miércoles)

Toma el miércoles de la semana original como un horizonte cíclico de 24 h, con los 19 aviones.

## Datos

- `data/raw/`: generados con `generar_datos_prueba.py` (demanda del miércoles, mantenimiento de los 19 aviones
  reubicado dentro de las 24 h con su duración original de 6 a 12 h).
- 50 commodities y 2.224,9 t de demanda.
- **Frecuencias:** de las 25, se dejaron en 0 a mano 14 y quedan 11 (detalle en `data/raw/INSTANCIA.md`). Con
  `ceil(1/7) = 1` se exigía volar las 25, pero en 24 h la mayoría de las rotaciones no alcanza a volver a su
  aeropuerto con el mantenimiento. `verificar_frecuencias.py` confirma que con las 25 la instancia es infactible
  incluso en la red optimista (una relajación) y con interchanges: hay que quitar al menos 11.

## Resultados (margen validado, USD)

| Método | Margen | Carpeta |
|---|---|---|
| Heurística (DT = 2 h) | 608.967 | `resultados/heuristica_dt2/` |
| + interchanges | 678.263 | `resultados/heuristica_dt2_interchange/` |
| LNS, 6 h (14 mejoras; 46 de 119 vecindarios con óptimo demostrado) | **879.369** | `resultados/lns/` |
| MILP exacto en tiempo continuo | sin memoria tras 31 min de presolve (4,5 M de columnas, 3,3 M de binarias) | `resultados/milp_exacto/gurobi.log` |
| Cota optimista (relajación lineal, DT = 1 h, PDHG) | **1.017.395**: el LNS pierde a lo más 13,6 % | `resultados/cota_optimista_dt1_pdhg/` |

El LNS sube 30 % sobre la heurística con interchanges. En horizontes cortos, la heurística sola deja mucho margen
sin capturar.

## Lo que falta: la cota

La cota optimista ([`../README_cota_optimista.md`](../README_cota_optimista.md)) da una cota superior real del
margen. La solución del LNS ya se verificó en la red optimista de 1 h: cumple todas sus restricciones, con objetivo
884.080 frente a un margen validado de 879.369.

```bash
# 1) cota rápida: relajación lineal de 30 min (6,6 M de variables), hasta 6 h
py pruebas_milp/1_dias/ejecutar.py --solo-milp --modelo cota --dt-cota 0.5 --relajacion-cota --tiempo-cota 21600

# 2) cota MILP de 30 min (12 h)
py pruebas_milp/1_dias/ejecutar.py --solo-milp --modelo cota --dt-cota 0.5 --tiempo-cota 43200

# 3) si cupo con holgura: la de 15 min (13,1 M de variables), 12 h
py pruebas_milp/1_dias/ejecutar.py --solo-milp --modelo cota --dt-cota 0.25 --tiempo-cota 43200
```

La cota se compara con el LNS: `pérdida máxima = (cota − 879.369) / cota`.

**Ojo:** en 24 h casi no caben rotaciones largas y solo quedan 11 de las 25 frecuencias. Para medir lo que pasa en
la semana, la prueba principal es la de 2 días.
