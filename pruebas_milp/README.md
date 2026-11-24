# Pruebas de horizonte reducido para el MILP integrado

Esta carpeta contiene **dos instancias listas para correr**, sin haber tocado ningún archivo existente del repositorio:

| Prueba | Días originales | Horizonte | Commodities `(od, día)` | Toneladas | `s_max_seguro` |
|---|---|---:|---:|---:|---:|
| [`2_dias/`](2_dias/) | miércoles + jueves (3-4) | 48 h | 69 | 3.770,8 t | 28 |
| [`3_dias/`](3_dias/) | miércoles + jueves + viernes (3-5) | 72 h | 118 | 6.117,4 t | 41 |

La de **2 días está lista para ejecutar de inmediato**; la de 3 días también, pero su MILP exacto es bastante más grande.

## Qué se hizo

1. `comun/generar_datos_prueba.py` creó `2_dias/data/raw` y `3_dias/data/raw` con los 11 archivos que leen todos los
   códigos. La demanda de los días elegidos se recola en `mon, tue, ...`; las frecuencias se escalan con
   `ceil(f * D / 7)`; las ventanas de mantenimiento de los 19 aviones se reubican dentro del horizonte conservando su
   duración; `week_start` pasa a ser `2026-03-04`.
2. `comun/preparar_codigo.py` copió el código de la rama a `comun/` y cambió **sólo** los literales del horizonte:
   `H=168` y `DIAS=range(1,8)` pasan a leerse de `H_PRUEBA` y `DIAS_PRUEBA`; el `168.0` del cierre cíclico del
   submodelo de carga también usa esa variable. El resto es copia textual.
3. `comun/ejecutar_prueba.py` (llamado por `2_dias/ejecutar.py` y `3_dias/ejecutar.py`) fija `RAW`, `DIAS_PRUEBA`,
   `H_PRUEBA`, `BORDE=flexible` y encadena: heurística → interchanges → **LNS** → MILP exacto. El MILP sin transbordos ya no corre por defecto
   (`--modelo sin_transbordos` para correrlo).
4. `busqueda_por_avion.py` (el LNS) se copió a `comun/` sin cambios. Corre con el mismo modelo que el MILP exacto
   (`--modelo continuo --exacto --borde flexible`, mismo `s_max_seguro`) y parte de la misma solución inicial, así que
   la diferencia de margen entre `lns/` y `milp_exacto/` se debe sólo a resolver por vecindarios o de una vez.

## Cómo correr

```bash
# 2 días: primero, y con todo por defecto
py pruebas_milp/2_dias/ejecutar.py

# 3 días
py pruebas_milp/3_dias/ejecutar.py

# sólamente la heurística de 2 días
py pruebas_milp/2_dias/ejecutar.py --solo-heuristica

# estimar tamaño del MILP exacto de 3 días (requiere Gurobi y una heurística previa)
py pruebas_milp/3_dias/ejecutar.py --estimar

# correr sólo el LNS (vecindarios ventana, avión y par), desde la heurística ya guardada
py pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo lns

# todo menos el LNS
py pruebas_milp/2_dias/ejecutar.py --sin-lns

# correr sólo el MILP exacto, con 6 h de límite
py pruebas_milp/3_dias/ejecutar.py --solo-milp --modelo exacto --tiempo-exacto 21600
```

Requiere Gurobi con licencia (el subsolver de carga usa HiGHS/Gurobi según `SOLVER`). Los resultados quedan en
`pruebas_milp/<D>_dias/resultados/`.

## Decisiones importantes

- **No se redujo la flota.** Se conservan los 19 aviones para que la comparación heurística vs MILP use exactamente
  la misma capacidad. Como no existe una ventana de 2 o 3 días que contenga los 19 mantenimientos, éstos se
  reubicaron dentro del horizonte conservando su duración. Es una instancia artificial, pero **idéntica para ambos
  métodos**.
- **`s_max_seguro` en vez de `--smax cota`.** Con `DT=2` la heurística tiene 24/36 bloques; la cota ajustada del MILP
  (`cota_posiciones`) da 20-23/33-36 y podría rechazar un start con más vuelos que posiciones. Se usa una cota superior
  válida (`ceil(H / ciclo_mínimo) + 1`, guardada en `config_prueba.json`) para que ningún start sea rechazado. Es una
  cota más floja, pero no corta soluciones factibles.
- **Borde flexible e interchanges.** La heurística se refresca con `reasignar_operadores.py` y el MILP exacto corre con
  `--exacto --forzar --borde flexible`. Así ambos resuelven el mismo problema con cambio de filial.
- **No compare el margen de esta prueba contra 7,14 M o 7,52 M USD** de la semana completa. Compare el margen de la
  heurística contra el del MILP **dentro de la misma carpeta `<D>_dias`**.

## Tamaños esperados del MILP exacto (con `s_max_seguro`)

| Prueba | Binarias de transbordo | Flujos transbordados | Variables totales aprox. |
|---|---:|---:|---:|
| 2 días | ~11 M | ~5 M | ~16 M |
| 3 días | ~24 M | ~10 M | ~34 M |

Para 2 días esto es unas 6 veces la instancia R4 (1,75 M variables); para 3 días, unas 20 veces. En 32 GB con NoRel,
2 días tiene posibilidades de cerrar; 3 días conviene reportar el mejor incumbent validado aunque no cierre el gap.

## Regenerar

```bash
py pruebas_milp/comun/preparar_codigo.py
py pruebas_milp/comun/generar_datos_prueba.py
```

Ninguno de los dos scripts escribe fuera de `pruebas_milp/`.
