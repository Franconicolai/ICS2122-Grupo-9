# Pruebas de horizonte reducido para el MILP integrado

Esta carpeta contiene **tres instancias listas para correr**:

| Prueba | Días originales | Horizonte | Commodities `(od, día)` | Toneladas | `s_max_seguro` |
|---|---|---:|---:|---:|---:|
| [`1_dias/`](1_dias/) | miércoles (3) | 24 h | 50 | 2.224,9 t | 15 |
| [`2_dias/`](2_dias/) | miércoles + jueves (3-4) | 48 h | 69 | 3.770,8 t | 28 |
| [`3_dias/`](3_dias/) | miércoles + jueves + viernes (3-5) | 72 h | 118 | 6.117,4 t | 41 |

**Estado (26 de noviembre).** El MILP exacto en tiempo continuo se quedó sin memoria en 32 GB en 1 día (4,5 M de
columnas y 3,3 M de binarias, tras 31 min de presolve) y en 2 días (~16 M de variables). Por eso el ejecutor ahora
corre por defecto el **LNS** y la **cota optimista**: la red espacio-tiempo optimista
(`modelo_integrado_espacio_tiempo.py --optimista`), una relajación demostrada del problema en tiempo continuo. Su cota
es una cota superior real del margen aunque Gurobi no cierre el gap, y con ella sale un gap verdadero de cuánto pierden
las heurísticas. El método, la demostración y su verificación están en
[`README_cota_optimista.md`](README_cota_optimista.md). El MILP exacto sigue disponible con `--modelo exacto`.

La prueba principal es la de **2 días**, que conserva 23 de las 25 frecuencias. La de 1 día solo conserva 11, porque
en 24 h la mayoría de las rotaciones no alcanza a volver a su aeropuerto con el mantenimiento.

Resultados (margen validado, USD; la cota es la relajación lineal de la red optimista con bloques de 1 h, resuelta con PDHG, `--metodo-lp 6`):

| Prueba | Heurística | + interchanges | LNS | MILP exacto continuo | Cota optimista |
|---|---|---|---|---|---|
| 1 día | 608.967 | 678.263 | **879.369** (6 h) | sin memoria | **1.017.395**: el LNS pierde a lo más 13,6 % |
| 2 días | 1.079.185 | 1.392.331 | **1.780.467** (12 h) | sin memoria | ≈ 2.236.135 (*): el LNS perdería a lo más ≈ 20,4 % |

(*) En 2 días PDHG no alcanzó la tolerancia de factibilidad dual en 4, 4 y 8 h. El valor objetivo quedó estable en
2.236.135 USD en las tres corridas, pero no es una cota certificada. Con barrera, la factorización pedía unos 36 GB y
no cupo en 32 GB.

## Qué se hizo

1. `comun/generar_datos_prueba.py` creó `2_dias/data/raw` y `3_dias/data/raw` con los 11 archivos que leen todos los
   códigos. La demanda de los días elegidos se recola en `mon, tue, ...`; las frecuencias se escalan con
   `ceil(f * D / 7)`; las ventanas de mantenimiento de los 19 aviones se reubican dentro del horizonte conservando su
   duración; `week_start` pasa a ser `2026-03-04`.
2. `comun/preparar_codigo.py` copió el código de la rama a `comun/` y cambió **sólo** los literales del horizonte:
   `H=168` y `DIAS=range(1,8)` pasan a leerse de `H_PRUEBA` y `DIAS_PRUEBA`; el `168.0` del cierre cíclico del
   submodelo de carga también usa esa variable. El resto es copia textual.
3. `comun/ejecutar_prueba.py` (llamado por `<D>_dias/ejecutar.py`) fija `RAW`, `DIAS_PRUEBA`, `H_PRUEBA`,
   `BORDE=flexible` y encadena: heurística → interchanges → **LNS** → **cota optimista**. El MILP exacto en tiempo
   continuo (`--modelo exacto`) y el MILP sin transbordos (`--modelo sin_transbordos`) solo corren si se piden.
4. `busqueda_por_avion.py` (el LNS) se copió a `comun/` sin cambios. Corre con el mismo modelo que el MILP exacto
   (`--modelo continuo --exacto --borde flexible`, mismo `s_max_seguro`) y parte de la misma solución inicial, así que
   la diferencia de margen entre `lns/` y `milp_exacto/` se debe sólo a resolver por vecindarios o de una vez.

## Cómo correr

```bash
# 2 días: heurística, interchanges, LNS y cota optimista (30 min). El orden recomendado está en 2_dias/README.md
py pruebas_milp/2_dias/ejecutar.py

# 1 día: solo falta la cota (la heurística y el LNS ya están en 1_dias/resultados)
py pruebas_milp/1_dias/ejecutar.py --solo-milp --modelo cota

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

## Tamaños de la cota optimista

| Prueba | DT por defecto | Binarias de vuelo | Variables |
|---|---|---|---|
| 1 día | 15 min | 226 mil | 13,1 M |
| 2 días | 30 min | 249 mil | 14,1 M |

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
py pruebas_milp/comun/generar_datos_prueba.py      # 2 y 3 días
py pruebas_milp/comun/generar_datos_prueba.py 1    # 1 día
```

Regenerar una instancia deshace sus ajustes manuales de frecuencias (2 y 1 días; ver su `INSTANCIA.md`).
`comun/verificar_frecuencias.py` revisa si las frecuencias de una instancia se pueden cumplir y, con `--quitar`, deja
en 0 el mínimo necesario.

Ninguno de los dos scripts escribe fuera de `pruebas_milp/`.
