# Prueba de 3 días (miércoles + jueves + viernes)

Instancia de mayor fidelidad, preparada para correrse después de la de 2 días. Cubre 2026-03-04 a 2026-03-06 como un
horizonte cíclico de 72 h, con patrón alto-bajo-alto de demanda.

## Datos

- `data/raw/`: 11 archivos con `RAW` ya apuntando aquí desde el runner.
- Demanda: 118 commodities `(origen, destino, día)` y 6.117,4 t.
- Frecuencias: 25 mercados con frecuencia mínima; la máxima pasa de 6 a 3 (`ceil(6·3/7)`).
- Mantenimiento: los 19 aviones, reubicados dentro de las 72 h con su duración original (6-12 h).
- `config_prueba.json`: `s_max_seguro = 41`.

## Correr

```bash
py pruebas_milp/3_dias/ejecutar.py
```

Igual pipeline que la prueba de 2 días. Por defecto: heurística `DT=2`, interchanges, MILP sin transbordos 2 h y MILP
exacto 12 h con NoRel 1.800 s. Resultados en `resultados/`.

Si el exacto no avanza, primero mida el tamaño y luego baje el tiempo:

```bash
py pruebas_milp/3_dias/ejecutar.py --estimar
py pruebas_milp/3_dias/ejecutar.py --solo-milp --modelo exacto --tiempo-exacto 21600
```

## Expectativa

Con `s_max_seguro = 41`, el MILP exacto tiene del orden de **24 M binarias de transbordo** y **10 M flujos**. En una
máquina de 32 GB es probable que entregue incumbents, pero no es realista esperar cierre de gap. El resultado comparable
es el mejor margen **validado**, no la cota de Gurobi.
