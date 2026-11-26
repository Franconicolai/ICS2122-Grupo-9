# Cota optimista: cuánto pierden las heurísticas

El MILP exacto en tiempo continuo **se quedó sin memoria en 32 GB** en la instancia de 1 día y en la de 2 días. Por
ejemplo, la de 1 día tenía 4,5 M de columnas, 3,3 M de binarias y 50 M de no ceros, y falló tras 31 min de presolve.
Para medir de todos modos cuánto pierden las heurísticas se usa un sándwich de cotas:

```
mejor solución validada (heurística, LNS)  ≤  óptimo real (tiempo continuo)  ≤  cota de la red optimista
```

- **Abajo:** la heurística, los interchanges y el LNS entregan soluciones que pasan el validador.
- **Arriba:** la **red espacio-tiempo optimista** (`modelo_integrado_espacio_tiempo.py --optimista`). Es una
  relajación del problema en tiempo continuo, así que su cota de Gurobi es una cota superior real del margen, **aunque
  Gurobi no cierre el gap**.

```
pérdida máxima = (cota superior − margen validado) / cota superior
```

Es una cota de la pérdida: la real puede ser menor, porque la red optimista sobreestima un poco.

## Qué cambia respecto de la red de siempre

La red espacio-tiempo de siempre (la de la heurística) redondea cada vuelo hacia arriba. Sus soluciones son
factibles, pero su óptimo es el de un problema más restringido y no acota el óptimo real. La optimista redondea **a
favor del modelo**:

| Regla | Red de siempre | Red optimista |
|---|---|---|
| Duración de un vuelo + TAT | `ceil((τ + TAT) / DT)` bloques | `floor((τ + TAT) / DT)` bloques |
| Último vuelo de la rotación | su TAT termina dentro del horizonte | basta que aterrice dentro (el TAT puede cruzar el corte) |
| TTR de un transbordo | `ceil((aterrizaje + TTR) / DT)` | salida del vuelo + `floor((τ + TTR) / DT)` |
| Mantenimiento en tierra | bloques `floor(ini / DT)` a `ceil(fin / DT)` | `ceil((ini + TAT) / DT)` a `floor(fin / DT)` |
| Regla de 90 min lleno-lleno | si la salida *puede* ser antes de 90 min | solo si la grilla *asegura* que fue antes de 90 min |
| Interchanges | costo de la filial más barata | costo y handling de la filial más barata |

**Por qué es una relajación.** Cualquier solución factible en tiempo continuo se lleva a la red tomando el bloque
`floor(t / DT)` de cada salida. Si t₂ ≥ t₁ + τ + TAT, entonces `floor(t₂/DT) ≥ floor(t₁/DT) + floor((τ + TAT)/DT)`, y
lo mismo vale para el TTR y el mantenimiento. El día de salida no cambia porque DT divide 24 h.

**Verificado** con `--verificar-relajacion`, que lleva una solución validada a la red y revisa que cumpla todas sus
restricciones con objetivo ≥ su margen:

| Solución (tiempo continuo, horarios fuera de toda grilla) | DT | Margen validado | Objetivo en la red optimista |
|---|---|---|---|
| R4, mejor solución, sin interchanges | 1 h y 30 min | 868.026,70 | 868.026,70 (igual) |
| R4, mejor solución, con interchanges | 1 h y 30 min | 913.547,30 | 916.294,30 (+2.747, handling más barato) |
| 1 día, LNS de Sara (49 vuelos) | 1 h | 879.368,91 | 884.079,61 (+4.711) |

## Cómo se corre

`ejecutar_prueba.py` corre por defecto el LNS y la cota optimista (`--modelo ambos`); el MILP exacto solo si se pide
(`--modelo exacto`). La cota:

- usa todos los aviones libres, interchanges relajados y las desigualdades de enlace fuerte (`B ≤ min(D, P)·z`), que
  ajustan la relajación sin cortar soluciones enteras;
- parte de la mejor solución disponible (la del LNS si existe), llevada a la red con `floor(t / DT)`. No cambia la
  cota, pero le da a Gurobi una solución desde el principio, y el gap se informa contra ella;
- usa `MIPFocus = 3`, porque interesa bajar la cota y no encontrar soluciones;
- si Gurobi no termina la raíz, informa la cota como **no disponible** en vez de la cota trivial;
- guarda `resultados/cota_optimista_dt<DT>/cota_optimista.json`, con `cota_superior_usd` y `gap_contra_corrida`.

| Opción de `ejecutar.py` | Uso |
|---|---|
| `--modelo cota` | solo la cota |
| `--dt-cota` | horas por bloque; por defecto 0,25 en 1 día, 0,5 en 2 días y 1 en 3 días |
| `--tiempo-cota` | segundos de Gurobi (por defecto, los de `--tiempo-exacto`) |
| `--relajacion-cota` | solo la relajación lineal: más rápida y más floja, pero igual válida |
| `--estimar` | solo el tamaño |

## Tamaños (19 aviones, transbordos e interchanges)

| Instancia | DT | Binarias de vuelo | Variables |
|---|---|---|---|
| 1 día | 1 h / 30 min / 15 min | 58 mil / 114 mil / 226 mil | 3,3 M / 6,6 M / 13,1 M |
| 2 días | 1 h / 30 min | 125 mil / 249 mil | 7,1 M / 14,1 M |

Comparadas con el MILP exacto continuo, tienen unas 13 a 45 veces menos binarias (3,3 M en 1 día, ~11 M en 2 días).
Con DT más gruesa la cota es más floja, porque cada vuelo puede ganar hasta un bloque, pero igual válida.

## Riesgos

- **Tiempo de la raíz.** En el notebook de 8 GB, la raíz de R4 con DT = 1 h (0,8 M de variables) no terminó en
  4 min. Con 7 a 14 M de variables puede tomar horas en 32 GB. Por eso conviene partir por `--relajacion-cota`.
- **Cota floja.** En R4, la relajación de la red espacio-tiempo con todos los aviones libres quedaba ~47 % sobre la
  mejor solución. Si pasa algo parecido, el resultado sería "las heurísticas pierden a lo más ~40 %": verdadero, pero
  poco informativo. Ramificar (la cota MILP, sin `--relajacion-cota`) es lo que la baja.

## Frecuencias que no caben en el horizonte

`comun/verificar_frecuencias.py` revisa si las frecuencias mínimas de una instancia se pueden cumplir, con un modelo
solo de rotaciones (sin carga), en sus dos versiones:

- la **optimista** es una relajación: si es infactible, ninguna solución real las cumple;
- la **pesimista** es como la heurística: si es factible, existe una solución real.

Con `--quitar` deja en 0 el mínimo de frecuencias que hace factible la versión optimista. Resultados:

- **2 días** (23 frecuencias): factible en las dos versiones con DT = 2, 1 y 0,5 h;
- **1 día** con las 25 frecuencias: infactible, también con interchanges. Hay que quitar al menos 11. La instancia de
  `1_dias/` tiene 14 quitadas a mano.

```bash
# con RAW, DIAS_PRUEBA y H_PRUEBA de la instancia
py pruebas_milp/comun/verificar_frecuencias.py --dt 0.5
```
