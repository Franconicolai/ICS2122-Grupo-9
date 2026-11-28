# ICS2122 Capstone, grupo 9: itinerario semanal de una flota carguera

Código del informe final. Para una semana cíclica de 168 h, decide a la vez la rotación de los 19 aviones, la ruta de
cada tonelada de carga y la filial que opera cada vuelo, maximizando el margen neto semanal.

**Solución final:** 7.520.006 USD por semana, aprobada por el validador sin violaciones. Está en
[`data/results/RamaB_interchange_continua/`](data/results/RamaB_interchange_continua/).

Todos los resultados del informe ya están guardados en el repositorio. Para revisarlos no hace falta ejecutar nada.

## Dónde está cada parte del informe

| Parte del informe | Código | Resultados |
|---|---|---|
| Validación de todas las soluciones | `src/validador.py` | `validador_ok` y `violaciones` en cada `indicadores_kpi.json` |
| Solución inicial (red espacio-tiempo) | `correr_heuristica.py`, que usa `src/` | `data/results/Ejecucion_con_intervalos_de_2_horas/`, `data/results/Heuristica_dt1_*` |
| Búsqueda en vecindarios grandes (LNS) | `busqueda_por_avion.py` | `data/results/RamaB_red_dt1/`, `RamaB_interchange_continua/` (final), `RamaB_grandes/` |
| MILP de reparación (tiempo continuo, transbordos y filiales) | `gurobi_model.py`, `milp_continuo_transbordos.py`, `warm_start_milp.py` | Lo usa la LNS en cada vecindario |
| Filiales con los vuelos fijos | `src/asignar_operadores.py`, `reasignar_operadores.py` | |
| Caso base | `caso_base_E3/caso_base_v3.py` (final, con cambio de operador); `E2_G09/caso_base_v2.py` (Entrega 2, operador fijo) | Se generan al ejecutar |
| Generación de columnas (método alternativo) | `generacion_columnas/modelo_final.py` | `generacion_columnas/resultados_d2/` |
| Sensibilidad de parámetros | `crear_escenario.py`, `evaluar_escenario.py`, `ejecutar_sensibilidad.py`, `analizar_sensibilidad.py` | `data/results/sensibilidad/` (resumen en `informe/resumen_sensibilidad.md`) |
| Sensibilidad del cambio de operador | `sensibilidad_operadores.py`, `analizar_sensibilidad_operadores.py`, `generar_grafico_tradeoff_operadores.py` | `data/results/sensibilidad_operadores/` |
| Aviones sin usar | `prueba_ociosos_ramaB.py` | En consola |
| Comparación de métodos en instancias reducidas (R4, R10) | `generar_instancia.py` | `data/instancias/`, `docs/README_instancias_reducidas.md` |
| Escalabilidad del MILP completo y cota superior | `modelo_integrado_espacio_tiempo.py`, `pruebas_milp/` | `pruebas_milp/<D>_dias/resultados/` |

## Requisitos

- Python 3.10 o superior (probado con 3.11).
- Gurobi con licencia académica completa. La licencia de prueba que trae `pip install gurobipy` limita el tamaño del
  modelo y no alcanza para la instancia completa.
- Dependencias:

  ```bash
  pip install -r requirements.txt
  ```

- Memoria: la solución inicial corre en un notebook. La LNS de la solución final se corrió en un equipo de 32 GB.

Todos los comandos se ejecutan desde la raíz del repositorio. En Windows, `python` puede ser `py`. Los comandos con
variables de entorno usan la sintaxis de bash (`VAR=valor python ...`); en PowerShell, defina antes
`$env:VAR="valor"`.

## Datos

- `data/raw data/`: los 11 archivos del enunciado (aeropuertos, flota, tramos, demanda, costos, derechos de tráfico,
  mantenimiento y reglas operacionales). Todos los scripts los leen desde ahí. Para usar otra carpeta, se define la
  variable de entorno `RAW`.
- `data/escenarios/`: escenarios de sensibilidad. Los crea `crear_escenario.py`.
- `data/instancias/`: instancias reducidas usadas para comparar métodos.

## Formato de los resultados

Cada carpeta de `data/results/` es una corrida y contiene:

| Archivo | Contenido |
|---|---|
| `itinerario_vuelos.csv` | Vuelos de cada avión: tramo, horario y filial que opera |
| `carga_transportada.csv` | Toneladas por demanda y vuelo |
| `transferencias_carga.csv` | Transbordos entre aviones |
| `indicadores_kpi.json` | KPIs (margen, demanda servida, ocupación, etc.) y resultado del validador |
| `progreso.csv` | Solo en corridas de LNS: cada vecindario probado, si se aceptó y el margen validado |
| `metadata.json` | Fecha, descripción y corrida de partida |
| `modelo_resuelto.pkl` | Solución completa, para usarla como punto de partida de otra corrida |

## Reproducir la solución final

Cada paso parte de la carpeta que deja el anterior. Como Gurobi trabaja con límites de tiempo, una nueva corrida
puede dar un margen algo distinto.

**1. Solución inicial con bloques de 2 h** (~30 min; 6.310.307 USD):

```bash
python correr_heuristica.py --dt 2 --salida data/results/Ejecucion_con_intervalos_de_2_horas
```

**2. Refinar con bloques de 1 h** (tres corridas de ~30 min; 6.345.128 USD):

```bash
ENLACE_FUERTE=1 python correr_heuristica.py --dt 1 --start data/results/Ejecucion_con_intervalos_de_2_horas --salida data/results/Heuristica_dt1_desde_2h
ENLACE_FUERTE=1 python correr_heuristica.py --dt 1 --start data/results/Heuristica_dt1_desde_2h --salida data/results/Heuristica_dt1_iter2
ENLACE_FUERTE=1 SOLO=AND python correr_heuristica.py --dt 1 --tlim-op 300 --start data/results/Heuristica_dt1_iter2 --salida data/results/Heuristica_dt1_iter3_AND
```

**3. Búsqueda por avión y por par en la red espacio-tiempo de 1 h** (punto de partida de la LNS; 7.337.778 USD con
las filiales asignadas):

```bash
python busqueda_por_avion.py --corrida data/results/Heuristica_dt1_iter3_AND --dt 1 --vecindario avion,par --tiempo 1200 --vueltas 20 --salida data/results/RamaB_red_dt1
```

**4. LNS en tiempo continuo con cambio de operador** (12 h; 7.520.006 USD):

```bash
python busqueda_por_avion.py --modelo continuo --interchange --corrida data/results/RamaB_red_dt1 --vecindario ventana,avion,par --ventana-h 12 --ventana-paso 6 --desplazar 2 --desplazar-aviones 10 --desplazar-presupuesto 60 --tiempo 300 --norel 60 --saltar-sin-cambios --umbral-aceptar 100 --mejora-minima 2000 --orden uso --memoria 24 --vueltas 20 --horas 12 --salida data/results/RamaB_interchange_continua
```

En cada vecindario, el MILP de reparación optimiza los vuelos liberados, la carga, los transbordos y las filiales de
toda la red. Una mejora se acepta solo si el validador confirma que el margen sube más de 100 USD.

**5. Comprobación con vecindarios más grandes** (ventanas de 24 h y tríos de aviones; no encontró mejoras). El
resultado está en `data/results/RamaB_grandes/`, y el comando, en el paso 4 de `docs/comandos_32gb.txt`, con
`--corrida data/results/RamaB_interchange_continua`.

## Otras partes del informe

**Caso base.** El caso base final aplica la regla miope de la Entrega 2 bajo las mismas reglas que la solución final,
incluido el cambio de operador. Su documentación está en `caso_base_E3/documentacion_caso_base_v3.pdf`. El script
usa los módulos de `src/`, así que se copia ahí antes de ejecutarlo:

```bash
cp caso_base_E3/caso_base_v3.py src/
SOLVER=gurobi python src/caso_base_v3.py
```

Los resultados quedan en `data/results/caso_base_v3/`. La versión de la Entrega 2, con operador fijo, se ejecuta con
`SOLVER=gurobi python E2_G09/caso_base_v2.py`.

**Generación de columnas.** La formulación y sus supuestos están en `generacion_columnas/formulacion_modelo_cg.pdf`.
Este modelo usa sus propias reglas (sin transbordos entre aviones). Los pasos completos están al inicio de
`modelo_final.py`, donde el archivo aparece con su nombre anterior, `modelo_cg.py`. La corrida del informe:

```bash
cd generacion_columnas
python modelo_final.py --instancia completa --delta 2 --solver gurobi --salida resultados_d2/ --limite-cg-s 10800 --limite-dive-s 7200 --t-mip 7200 --metodo-lp primal --columnas-in calib_primal/columnas.json
```

**Sensibilidad.** Cada escenario mantiene los 387 vuelos de la solución final y reoptimiza las filiales y la carga.

```bash
python ejecutar_sensibilidad.py --grupo todos
python analizar_sensibilidad.py
```

Para un escenario aislado:

```bash
python crear_escenario.py --nombre combustible_+20 --combustible 1.2
python evaluar_escenario.py --escenario combustible_+20
```

**Sensibilidad del cambio de operador** (límites de cambios, permanencia con el operador base, costo por cambio).
El protocolo de cada análisis está en `data/results/sensibilidad_operadores/README.md`.

```bash
python sensibilidad_operadores.py
python analizar_sensibilidad_operadores.py
python generar_grafico_tradeoff_operadores.py
```

**Aviones sin usar.** Fuerza a volar a uno de los dos aviones ociosos de la solución final y valida el resultado:

```bash
python prueba_ociosos_ramaB.py scl    # AC-14 vuela MIA-SCL-MIA
python prueba_ociosos_ramaB.py uio    # AC-18 vuela MIA-UIO-MIA el jueves
```

**Escalabilidad del MILP completo y cota superior.** `pruebas_milp/` tiene instancias de 1, 2 y 3 días para comparar
la LNS con el MILP completo y con una cota superior. Instrucciones y resultados en
[`pruebas_milp/README.md`](pruebas_milp/README.md).

**Visualización.** `python visualization/main.py` abre en el navegador un visor de itinerarios. Muestra la corrida
guardada en `data/results/visualizacion_actual.json`, que se elige desde el menú de `main.py`.

## Estructura del repositorio

```
src/                         heurística de la solución inicial, submodelo de carga, filiales y validador
correr_heuristica.py         solución inicial (sin menú)
main.py                      menú interactivo: solución inicial y visualización
busqueda_por_avion.py        LNS
gurobi_model.py              MILP en tiempo continuo, indexado por posiciones
milp_continuo_transbordos.py el mismo MILP con transbordos (modo --exacto: filial como variable)
warm_start_milp.py           utilidades del MILP: punto de partida, carga y filiales
modelo_integrado_espacio_tiempo.py  MILP en red espacio-tiempo y red optimista (cota superior)
reasignar_operadores.py      filiales con los vuelos fijos
caso_base_E3/, E2_G09/       caso base final y caso base de la Entrega 2
generacion_columnas/         método alternativo, con sus datos y resultados
pruebas_milp/                instancias de 1, 2 y 3 días: LNS, MILP completo y cota
crear_escenario.py, evaluar_escenario.py, ejecutar_sensibilidad.py, analizar_sensibilidad.py
sensibilidad_operadores.py, analizar_sensibilidad_operadores.py, generar_grafico_tradeoff_operadores.py
prueba_ociosos_ramaB.py      prueba de los aviones sin usar
generar_instancia.py         instancias reducidas
visualization/               visor web
data/                        datos de entrada y resultados
docs/                        documentación detallada y bitácora
```

Estos archivos son de la exploración y no se usan en la solución final: `benders_*.py`,
`reoptimizacion_camino_mas_largo.py` y `data/results/` salvo las carpetas mencionadas en este README. Su historia está en
la bitácora.

## Documentación detallada

| Documento | Contenido |
|---|---|
| `docs/bitacora.md` | Desarrollo hito por hito, incluidos los métodos descartados |
| `docs/README_red_espacio_tiempo.md` | Red espacio-tiempo de la solución inicial |
| `docs/README_modelos_milp.md` | Modelos MILP integrados y cuándo usar cada uno |
| `docs/README_milp_exacto.md` | MILP exacto en tiempo continuo (modo `--exacto`) |
| `docs/README_interchanges.md` | Cambio de operador |
| `docs/README_instancias_reducidas.md` | Comparación de métodos en R4 y R10 y diseño de los vecindarios |
| `pruebas_milp/README_cota_optimista.md` | Cota superior: red optimista y demostración de que es una relajación |
