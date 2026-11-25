"""Modelo final por rutas: generación de columnas sobre una red tiempo-espacio cíclica.

Implementa EXACTAMENTE lo definido en formulacion_modelo_cg.tex / .pdf (léase primero: ahí están la formulación
matemática, los supuestos y su sustento en la literatura). Este archivo es el ÚNICO código del modelo; los KPI viven
en kpis.py (independiente del método) y la lectura de datos en datos.py.

=====================================================================================================================
1. QUÉ HACE (un solo modelo, sin etapas)
=====================================================================================================================
  Maestro  = particionamiento de rutas semanales por avión (una ruta por avión) + carga por commodity-día:
             directa, o THROUGH (la misma carga sigue a bordo del MISMO avión durante una cadena de 2..cadena_max
             vuelos consecutivos, también si el avión cambia de operador en un aeropuerto de interchange), vía arcos
             compuestos. NO hay transbordo entre aviones. Capacidad exacta por payload y desagregación exacta por
             avión (filas M1-M8 del documento).
  Columna  = ciclo de exactamente UNA semana de UN avión: parte y termina en el mismo nodo, contiene SU ventana de
             mantenimiento, respeta derechos de tráfico, interchange (solo donde ambos operadores están habilitados),
             está en su operador original al cruzar el corte semanal y respeta el TAT:
               50 min  en escalas técnicas (PTY, SID) y donde el avión solo se reabastece SIN cambiar su carga
                       (vuelos vacíos consecutivos; carga through que sigue a bordo sin que nada suba ni baje,
                       aunque llegue y salga lleno),
               90 min  si llega lleno y sale lleno CAMBIANDO la carga (el modelo decide si un vuelo va al 100 %),
               70 min  en el resto de los casos.
             Cada vuelo de la columna lleva un MODO: N (normal), E (declarado vacío), F (puede ir al 100 %), o
             PN/PF (avión dedicado a una cadena through "pura", cuyo TAT intermedio es de 50 min).
  Pricing  = camino más largo con costos reducidos en una red acíclica (programación dinámica EXACTA, vectorizada con
             numpy). La red tiene 3 estados de TAT por nodo.
  Método   = un solo modelo resuelto por PRICE-AND-BRANCH HEURÍSTICO (sin branching), en cuatro piezas:
             (a) GENERACIÓN DE COLUMNAS sobre la relajación lineal del maestro; da una cota superior válida (cota de
                 Lagrange) y por eso se informa la brecha. Dos mejoras que NO cambian el modelo ni el óptimo del LP:
                 - generación PEREZOSA de filas y columnas de carga (Muter, Birbil y Bülbül 2013): los slots de vuelo
                   y los bloques through entran al maestro solo cuando una ruta los usa (--perezoso, por defecto sí);
                 - ESTABILIZACIÓN de duales por suavizado de Wentges (--estabilizar, --alpha-cg).
             (b) PRICE-AND-DIVE (heurística de cierre; --dive): fija rutas por rondas, regenerando columnas para los
                 aviones libres, hasta que todos tengan una ruta.
             (c) MIP FINAL sobre todo el conjunto de columnas generado (rutas binarias; z, zF, w enteras), partiendo
                 de la solución del dive. Es una cota INFERIOR del óptimo del problema completo.
             (d) Chequeos independientes y KPI (kpis.py) sobre el plan final.
             No hay garantía de optimalidad entera; la brecha contra la cota de Lagrange es la medida de calidad.

=====================================================================================================================
2. GUÍA RÁPIDA PARA EJECUTARLO CON GUROBI
=====================================================================================================================
  NOMBRE DEL ARCHIVO: en la entrega este archivo se llama modelo_final.py; en los comandos de abajo (escritos como
  modelo_cg.py) usa el nombre que tenga tu copia.

  Requisitos: Python 3.10+, numpy, gurobipy con licencia COMPLETA (la licencia de prueba/estudiante limita el tamaño y
  no sirve para la instancia completa). highspy (opcional) solo se usa en las pruebas de código. Deben estar en la
  misma carpeta: modelo_cg.py, kpis.py, datos.py, y la carpeta de datos con los 10 CSV originales
  (airports, traffic_rights, interchange_airports, legs_catalog, fleet, maintenance, landing_fees, cost_params,
  demand_weekly, demand_daily). Si tus CSV están en "data/raw data", usa  --datos "data/raw data".

  PASO 0 (1 minuto) Verifica que el código funciona en tu máquina (usa una instancia chica; no resuelve el problema):
      python modelo_cg.py --instancia mini3 --delta 6 --probar-codigo
    Debe terminar con "RESULTADO DE LAS PRUEBAS: OK, 0 fallas de chequeo" (las diferencias de pricing deben ser ~0).
    Con licencia completa, la prueba 10 también ejercita la capa de Gurobi (filas nuevas, cambio de coeficientes,
    cotas, método barrera); con la licencia limitada de prueba esa prueba también corre porque el LP es de juguete.

  PASO 1 (opcional, segundos) Mira el tamaño inicial del maestro sin resolverlo:
      python modelo_cg.py --instancia completa --delta 2 --solo-construir

  PASO 2 (RECOMENDADO antes de la corrida larga; ~25 min) Calibra con un tiempo fijo de 20 minutos de generación de
         columnas (NO uses pocas iteraciones: las primeras iteraciones son baratas y las últimas pueden costar 50 veces
         más; en la corrida con Δ = 6 h pasaron de 2-3 s a 50-150 s por iteración):
      python modelo_cg.py --instancia completa --delta 2 --solver gurobi --limite-cg-s 1200 --dive false --t-mip 60 \
             --metodo-lp primal --salida calib_primal/
    Al terminar (el MIP final con 20 min de columnas no tiene significado; ignóralo), mira las últimas líneas [CG n]:
      grep "^.CG" calib_primal/log.txt | tail -5
    Fíjate en (a) cuántas iteraciones alcanzó en 20 min, (b) t_lp y t_pricing de las últimas iteraciones y (c) cómo van
    LP y cota (la cota debe ir bajando hacia el LP). No hay una regla exacta; como guía, si en 20 min no pasó de unas
    20 iteraciones o las últimas iteraciones tardan más de 2-3 minutos, Δ = 2 no alcanzará a converger en un tiempo
    razonable: usa --delta 3 (mismo comando). Opcional: repite con --metodo-lp barrera --salida calib_barrera/ y quédate
    con el método que haya llegado a más iteraciones / mejor LP en los mismos 20 minutos.

  PASO 3 Corrida completa con Δ = 2 h (el resto de los parámetros tiene valores por defecto razonables):
      python modelo_cg.py --instancia completa --delta 2 --solver gurobi --salida resultados_d2/ \
             --limite-cg-s 10800 --limite-dive-s 7200 --t-mip 7200 --metodo-lp primal
    Tiempo máximo aproximado = construcción (segundos) + generación de columnas (<= --limite-cg-s) + dive
    (<= --limite-dive-s + --dive-cg-s) + MIP (<= --t-mip). Con los valores de arriba, hasta ~7 h; la corrida deja
    columnas.json guardado cada 20 iteraciones y al terminar la generación y el dive, así que puedes cortarla y
    reanudarla (PASO 5). Si prefieres una primera pasada rápida: Δ = 3 con los valores por defecto.
    Con Δ = 6 el comando es el mismo cambiando --delta 6 (y los límites por defecto bastan).
    Opciones útiles (todas las de la clase Parametros están disponibles como --nombre-con-guiones; las booleanas
    reciben true/false, por ejemplo --dive false):
      --limite-cg-s 7200      segundos máximos de generación de columnas (por defecto 3600)
      --gap-cg 0.001          la generación termina si (cota de Lagrange - LP)/LP baja de este valor (por defecto 0,1 %)
      --t-mip 3600            segundos máximos del MIP final (por defecto 1800)
      --gap-mip 0.01          brecha relativa con que se detiene el MIP
      --hilos 8               hilos de Gurobi (por defecto todos)
      --msg                   muestra además el log interno de Gurobi en cada LP (ruidoso; el log del MIP siempre se ve)
      --params-gurobi "MIPFocus=1,Heuristics=0.2"   cualquier parámetro de Gurobi (ver sección 4)
      --cadena-max 2          largo máximo de las cadenas de carga through (por defecto 2, decisión del equipo)
      --delta 3               bloques de 3 h (más fino = más preciso y MÁS GRANDE; ver documento, sección 10)
      --metodo-lp primal|dual|barrera|auto   algoritmo del LP maestro (sección 4)
      --estabilizar true|false  y  --alpha-cg 0.8   suavizado de duales (sección 4)
      --perezoso true|false   generación perezosa de filas de carga (por defecto true; false = maestro completo, solo
                              para comparar en instancias chicas)
      --dive true|false       price-and-dive antes del MIP (por defecto true; false = MIP directo con el LP)
      --dive-umbral 0.9 --dive-min-fijar 2 --dive-cg-s 900 --dive-max-iter 40 --limite-dive-s 5400   (sección 4)

  PASO 4 Mira los resultados en la carpeta --salida:
      itinerario.csv   un vuelo por fila: avión, operador, origen, destino, salida_h, llegada_h, carga_t, modo
      carga.csv        manifiesto: toneladas entregadas por OD y día, cadena de vuelos que recorre y operador
      kpis.json        KPI (margen neto, ingresos, costos, ocupación, ...), diagnóstico de la generación de columnas,
                       del dive y del MIP, y lista de chequeos que fallaron (debe estar vacía)
      columnas.json    todas las rutas generadas (permite reanudar; ver PASO 5)
      log.txt          copia del log de la corrida
    Los KPI también se pueden recalcular a mano:  python kpis.py resultados_d2/itinerario.csv resultados_d2/carga.csv

  CORTAR LA CORRIDA: si necesitas detenerla durante la generación de columnas, presiona Ctrl+C UNA vez: el código guarda
  las rutas en columnas.json y escribe el comando para continuar. (Durante el dive o el MIP, Ctrl+C no guarda nada
  nuevo: se conserva el columnas.json guardado al terminar la generación.) Si el computador se duerme o se cierra la
  terminal la corrida se pierde; en Mac usa:  caffeinate -i python modelo_cg.py ...  (mantiene el equipo despierto).

  PASO 5 Reanudar sin repetir la generación de columnas (por ejemplo, para dar más tiempo, cambiar la brecha del MIP
         o repetir el dive con otro umbral):
      python modelo_cg.py --instancia completa --delta 2 --solver gurobi --salida resultados_d2b/ \
             --columnas-in resultados_d2/columnas.json --max-iter 0 --t-mip 7200
    (--max-iter 0 salta la generación de columnas y pasa directo al dive y al MIP con las columnas guardadas
    [--dive false para ir directo al MIP]; con un --max-iter mayor que 0 continúa generando columnas desde las
    guardadas. Los parámetros delta, cadena-max y los datos deben ser los mismos que en la corrida original; el código
    lo verifica. Las filas de carga perezosas se vuelven a crear solas a partir de las rutas leídas.)

=====================================================================================================================
3. CÓMO LEER EL LOG
=====================================================================================================================
  [maestro]  tamaño INICIAL del maestro. Con generación perezosa solo incluye las filas de carga directa; las demás
             (slots con carga through y bloques through) se agregan cuando una ruta las usa. Es normal que "filas" en
             [CG n] crezca durante la corrida.
  [CG n]     una línea por iteración de generación de columnas:
               LP         objetivo de la relajación lineal restringida (sube hasta el valor del LP completo).
               cota       mejor cota superior válida del LP completo (cota de Lagrange); LP <= óptimo del LP <= cota.
               alfa       peso del suavizado de Wentges con el que se separó finalmente (0,0 = duales sin suavizar).
               misprice   cuántas veces hubo que reducir alfa en esa iteración porque el punto suavizado no encontró
                          rutas nuevas (normal que sea 0 o 1; sube cerca de la convergencia).
               nuevas     columnas agregadas; cols/filas = columnas y filas totales del maestro; t_lp / t_pricing =
                          segundos del LP y del pricing en esa iteración; t = tiempo acumulado.
             Termina cuando no hay rutas con costo reducido positivo con duales sin suavizar (convergió), cuando
             (cota - LP)/LP baja de --gap-cg, o por --limite-cg-s / --max-iter.
  [CG fin]   motivo de término, LP final, cota y tamaño final.
  [dive n]   ronda n del price-and-dive: qué aviones se fijan y su valor LP; luego líneas [dive n k] con la generación
             de columnas de los aviones que quedan libres (sin cota ni suavizado: solo busca rutas compatibles con lo
             ya fijado). [dive fin]: objetivo con todas las rutas fijas (carga continua) frente al LP sin fijar; la
             diferencia entre ambos es lo que cuesta la integralidad de las rutas en esta heurística.
  [maestro final]  filas/columnas del maestro al terminar (cuántos slots y bloques through terminaron activos).
  [MIP]      estado final del solver, objetivo y cota. Es el valor del maestro entero restringido a las columnas
             generadas (price-and-branch): una cota INFERIOR del óptimo; la brecha contra la cota de Lagrange se informa.
  [KPI]      indicadores del plan final (kpis.py). [chequeos] N fallas: debe ser 0. Los chequeos verifican de forma
             independiente cada ruta, la carga, las frecuencias y el TAT en horas con la carga real.

=====================================================================================================================
4. OPCIONES DEL MÉTODO Y PARÁMETROS DE GUROBI
=====================================================================================================================
  --metodo-lp (algoritmo del LP maestro durante la generación de columnas y el dive)
    primal   (por defecto) simplex primal: re-optimiza rápido al agregar columnas (la base anterior sigue siendo
             primal factible). Recomendado mientras el LP sea manejable.
    dual     simplex dual: puede ser más rápido cuando entran filas nuevas (generación perezosa) o se fijan cotas.
    barrera  punto interior SIN crossover durante la generación (duales más "centrales", muchas veces menos
             oscilantes; sin warm start, así que cada LP parte de cero). Para el MIP final el código restablece el
             crossover. Conviene probarlo si el simplex tarda mucho por iteración cuando el LP es muy grande.
    auto     deja que Gurobi elija (Method=-1).
    Cómo elegir: corre el PASO 2 con primal y con barrera y compara t_lp. Si pasas Method=... en --params-gurobi, ese
    valor manda sobre --metodo-lp.
  Estabilización (--estabilizar true, --alpha-cg 0.8): el pricing no usa los duales del LP, sino una mezcla
    alfa*(mejores duales vistos) + (1-alfa)*(duales actuales). Si no encuentra rutas, baja alfa hasta 0 (duales sin
    suavizar), de modo que la convergencia y la cota son exactas. Alfa más alto (0,9) estabiliza más pero hace más
    "misprice"; con 0 no hay suavizado. Resultado del LP: idéntico con o sin estabilización; cambia el nº de iteraciones.
  Price-and-dive (--dive true):
    --dive-umbral 0.9       se fijan los aviones cuya mejor ruta tiene valor LP >= 0,9 (aviones ya casi enteros)
    --dive-min-fijar 2      mínimo de aviones fijados por ronda (aunque ninguno llegue al umbral)
    --dive-cg-s 900         segundos máximos de generación de columnas en cada ronda
    --dive-max-iter 40      iteraciones máximas por ronda
    --limite-dive-s 5400    tiempo total del dive; al agotarse se fijan de una vez los aviones que quedan
    Más rondas (umbral alto, min-fijar bajo) = mejor calidad pero más tiempo. Para una prueba rápida: --dive-umbral 0.7
    --dive-min-fijar 4 --dive-max-iter 15.
  Parámetros de Gurobi (--params-gurobi "Nombre=valor,Nombre=valor"):
    Durante la generación de columnas se usa el método de --metodo-lp (Method=0 por defecto). Para el MIP final se
    vuelve a Method=-1 (automático) y Crossover=-1 salvo que fijes esos parámetros tú mismo.
    MIPFocus=1        si el MIP no encuentra buenas soluciones factibles (prioriza soluciones sobre la cota)
    Heuristics=0.2    más tiempo en heurísticas
    NodefileStart=8   (GB) escribe nodos a disco si se acaba la memoria
    NumericFocus=1    si Gurobi advierte problemas numéricos (los coeficientes van de 1e-3 a 1e6)
    Threads=8         equivale a --hilos
  El MIP parte con una solución inicial parcial: la del dive (--dive true) o, sin dive, para cada avión la ruta con
  mayor valor en el LP (--inicio-mip false lo desactiva).

=====================================================================================================================
5. MAPA DEL ARCHIVO (sigue el orden del documento)
=====================================================================================================================
  Parametros           parámetros y su significado.
  LP                   envoltura de Gurobi / HiGHS: filas y columnas incrementales, cambio de coeficientes, cotas,
                       duales, método del LP, MIP.
  preparar             datos derivados: bloques de TAT (tau50/70/90), tramos sensibles, mantenimiento, slots de vuelo.
  _compuestos          arcos compuestos de carga through (Sección "Notación" del documento).
  _arcos               tabla de arcos de la red de pricing, con sus estados de TAT.
  construir_maestro    filas y columnas de la carga directa; asegurar_slot / asegurar_bloque crean bajo demanda las filas y
                       columnas de slots y bloques through (generación perezosa).
  coef_columna / agregar_columna / rutas_iniciales   columnas lambda (rutas) del maestro.
  mu_virtual / pesos_arcos / rc_ruta   duales "virtuales" de las filas aún ausentes (mínimos factibles) y pesos del
                       pricing; mantienen exactos el pricing y la cota de Lagrange.
  pricing_avion        camino más largo exacto por avión (DP) y reconstrucción de la ruta.
  generar_columnas     lazo de generación de columnas (con estabilización de Wentges).
  price_and_dive       heurística de cierre entero por rondas.      resolver_entero   MIP final.
  chequear_* / repartir_carga   desagregación por avión y verificaciones independientes.
  correr / main        orquestación y línea de comandos.
  probar_codigo / verificar_pricing   pruebas del código (no resuelven el modelo).
"""
import argparse
import csv
import json
import math
import sys
import time
import traceback
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
from itertools import product
from pathlib import Path
from typing import Optional

import numpy as np

from datos import (OPS, HORAS_SEMANA, AEROPUERTOS_TECNICOS, MIN_TON_VUELO, cargar, operador_puede, recortar)

# Instancias reducidas SOLO para probar el código (no tienen significado económico).
MINI_AEROPUERTOS = ["MIA", "BOG", "UIO", "GUA", "SJO"]
MINI_AVIONES = ["AC-07", "AC-03", "AC-01", "AC-10"]
# mini3: incluye una OD de 3 vuelos (BRU-SID-VCP-SCL) para probar cadenas largas y cambios de operador
MINI3_AEROPUERTOS = ["MIA", "BOG", "BRU", "SID", "VCP", "SCL"]
MINI3_AVIONES = ["AC-07", "AC-03", "AC-01", "AC-10", "AC-15", "AC-17", "AC-19"]
INF = float("inf")
TOL_T = 1e-6                    # toneladas por debajo de las cuales la solución entera se considera 0 (ruido numérico)

# Modos de vuelo en una ruta y su clase de TAT / de peso
#   N : vuelo normal (carga entre 0 y la capacidad; en tramos "sensibles" a la regla de 90 min, estrictamente < payload)
#   E : declarado vacío (permite 50 min tras un vuelo vacío)
#   F : puede ir lleno al 100 % (regla de 90 min si llega lleno y sale lleno cambiando la carga)
#   PN/PF : avión dedicado a una cadena through "pura" (la carga no cambia en las escalas: 50 min); PF = puede ir lleno
CLASE_SALIDA = {"N": 0, "PN": 0, "E": 1, "F": 2, "PF": 2}     # de qué estados de TAT puede salir
TIPO_PESO = {"N": 0, "E": 1, "F": 2, "PN": 3, "PF": 3}        # fila de la tabla de pesos
# estados de TAT de un nodo: 0 = libre, 1 = llegó vacío (solo puede salir un vuelo E), 2 = llegó lleno (no sale un vuelo F)
ESTADOS_ORIGEN = {0: (0, 2), 1: (0, 1, 2), 2: (0,)}           # clase de salida -> estados de TAT desde los que puede salir


@dataclass
class Parametros:
    """Parámetros del modelo y del método. Cada campo es también una opción de línea de comandos:
    el campo `cadena_max` es `--cadena-max`, `limite_cg_s` es `--limite-cg-s`, etc."""
    # --- discretización y reglas operacionales ---
    delta: float = 6.0                # horas por bloque (debe dividir 168). 6 -> 28 bloques; 3 -> 56; 1,5 -> 112
    tat_h: float = 70 / 60            # TAT por defecto (ops_rules.yaml): 70 min
    tat_tec_h: float = 50 / 60        # TAT en escalas técnicas (PTY, SID): 50 min
    tat_sin_cambio_h: float = 50 / 60 # TAT donde el avión solo se reabastece sin cambiar su carga (decisión del equipo)
    tat_lleno_h: float = 90 / 60      # TAT si llega lleno y sale lleno cambiando la carga
    eps_no_lleno_t: float = 0.001     # "no lleno" es una desigualdad estricta: en vuelos N de tramos sensibles se usa payload - 1 kg
    cambio_operador: bool = True      # arcos de interchange (el avión puede cambiar de operador, también con carga a bordo)
    carga_through: bool = True        # carga que sigue en el mismo avión a lo largo de cadenas de vuelos consecutivos
    cadena_max: int = 2               # largo máximo (en vuelos) de una cadena through (decisión del equipo: 2)
    through_espera_bloques: int = 0   # bloques extra que el avión puede esperar entre vuelos de una cadena, con la carga a bordo
    kappa: float = 0.0                # costo USD por cambio de operador (supuesto confirmado: 0)
    frecuencias: bool = True          # exigir las frecuencias mínimas (con holgura penalizada en el maestro)
    pen_frecuencia: float = 1e6       # M de las holguras de frecuencia del maestro (USD por vuelo faltante)
    # --- generación de columnas ---
    max_iter: int = 2000              # iteraciones máximas (0 = no generar columnas; útil con --columnas-in)
    limite_cg_s: float = 3600.0       # segundos máximos de generación de columnas
    gap_cg: float = 0.001             # detener si (cota_lagr - LP) / LP <= gap_cg (0 = solo por convergencia o tiempo)
    tol_rc: float = 1e-4              # costo reducido mínimo (USD) para agregar una columna
    cols_por_avion: int = 4           # columnas máximas por avión e iteración
    estabilizar: bool = True          # suavizado de duales de Wentges (ver sección "Estabilización" del documento)
    alpha_cg: float = 0.8             # peso del centro de estabilidad en el suavizado (0 = sin suavizado)
    perezoso: bool = True             # slots y bloques de carga through entran al maestro solo cuando una ruta los usa
    # --- price-and-dive (heurística de cierre entero) ---
    dive: bool = True                 # después de la generación de columnas, fijar rutas por rondas (ver documento)
    dive_umbral: float = 0.9          # se fijan los aviones cuya mejor ruta tiene valor LP >= umbral
    dive_min_fijar: int = 2           # mínimo de aviones que se fijan por ronda (aunque ninguno llegue al umbral)
    dive_cg_s: float = 900.0          # segundos máximos de generación de columnas en cada ronda
    dive_max_iter: int = 40           # iteraciones máximas de generación de columnas en cada ronda
    limite_dive_s: float = 5400.0     # segundos máximos de todo el dive (luego se fija el resto de una vez)
    # --- solver y MIP ---
    solver: str = "gurobi"            # 'gurobi' | 'highs' (highs solo para pruebas chicas; si gurobipy no está, se usa highs)
    metodo_lp: str = "primal"         # algoritmo del LP maestro: primal | dual | barrera | auto (ver sección 4 de la guía)
    t_mip: float = 1800.0             # segundos máximos del MIP final
    gap_mip: float = 0.005            # brecha relativa del MIP
    hilos: Optional[int] = None       # hilos del solver (None = todos)
    params_gurobi: str = ""           # parámetros extra de Gurobi, ej. "MIPFocus=1,Heuristics=0.2"
    inicio_mip: bool = True           # partir el MIP con la ruta de mayor valor LP de cada avión (solo Gurobi)
    columnas_in: str = ""             # archivo columnas.json de una corrida anterior (reanudar)
    msg: bool = False                 # mostrar el log interno del solver en cada LP


def _ceil(v):
    return math.ceil(v - 1e-9)


# =============================================================================
# Wrapper LP/MIP con filas y columnas incrementales (Gurobi o HiGHS)
# =============================================================================
class LP:
    """Envoltura mínima de un solver para el maestro. Maximización. Filas con sentido '<', '>' o '='.
    Las columnas se agregan de a una (generación de columnas) y el LP se re-optimiza desde la base anterior.

    Métodos: nueva_fila, nueva_col, resolver_lp, objetivo, duales, valores, resolver_mip.
    duales() devuelve d(objetivo)/d(rhs) de cada fila; el signo de los duales de cada solver se calibra
    automáticamente con un LP de juguete (LP.calibrar), así que no hay que ajustarlo a mano.
    """

    _signo = {}

    def __init__(self, solver="highs", msg=False, hilos=None, params_gurobi="", metodo_lp="primal"):
        self.solver, self.msg, self.hilos = solver, msg, hilos
        self.nf = 0                       # filas creadas
        self.nc = 0                       # columnas creadas
        self.rhs = []                     # lado derecho de cada fila (para la cota de Lagrange)
        if metodo_lp not in ("primal", "dual", "barrera", "auto"):
            raise ValueError(f"metodo_lp debe ser primal, dual, barrera o auto (se recibió {metodo_lp!r})")
        self.metodo_lp = metodo_lp
        if solver == "highs":
            import highspy
            self.hs = highspy
            self.h = highspy.Highs()
            self.h.setOptionValue("output_flag", bool(msg))
            if hilos:
                self.h.setOptionValue("threads", int(hilos))
            if metodo_lp == "barrera":
                self.h.setOptionValue("solver", "ipm")
            self.h.changeObjectiveSense(highspy.ObjSense.kMaximize)
        elif solver == "gurobi":
            import gurobipy as gp
            self.gp = gp
            self.m = gp.Model("maestro")
            self.m.Params.OutputFlag = 1 if msg else 0
            if hilos:
                self.m.Params.Threads = int(hilos)
            self.m.ModelSense = gp.GRB.MAXIMIZE
            # algoritmo del LP maestro (sección 4 de la guía): primal = simplex primal, que re-optimiza desde la base
            # anterior al agregar columnas; dual; barrera = puntos interiores SIN crossover (duales más centrados, sin
            # partida en caliente); auto = decide Gurobi.
            self.m.Params.Method = {"primal": 0, "dual": 1, "barrera": 2, "auto": -1}[metodo_lp]
            if metodo_lp == "barrera":
                self.m.Params.Crossover = 0
            self.filas, self.vars, self._pend = [], [], False
            # parámetros extra elegidos por el usuario (se aplican a todo, también al MIP)
            self.params_usuario = {}
            for par in [p.strip() for p in str(params_gurobi or "").split(",") if p.strip()]:
                nombre, _, valor = par.partition("=")
                v = float(valor)
                self.params_usuario[nombre.strip()] = int(v) if v.is_integer() else v
            for nombre, v in self.params_usuario.items():
                self.m.setParam(nombre, v)
        else:
            raise ValueError(solver)

    def nueva_fila(self, sentido, rhs):
        """Agrega una fila vacía (sus coeficientes se completan al agregar columnas). Devuelve su índice."""
        if self.solver == "highs":
            lo, hi = {"<": (-INF, rhs), ">": (rhs, INF), "=": (rhs, rhs)}[sentido]
            self.h.addRow(lo, hi, 0, np.array([], dtype=np.int32), np.array([], dtype=np.float64))
        else:
            G = self.gp.GRB
            s = {"<": G.LESS_EQUAL, ">": G.GREATER_EQUAL, "=": G.EQUAL}[sentido]
            self.filas.append(self.m.addLConstr(self.gp.LinExpr(), s, rhs))
            self._pend = True
        self.rhs.append(float(rhs))
        self.nf += 1
        return self.nf - 1

    def nueva_col(self, obj, lb, ub, entradas=()):
        """Agrega una columna con costo `obj` (se maximiza), cotas [lb, ub] y coeficientes [(fila, valor), ...]."""
        entradas = list(entradas)
        if self.solver == "highs":
            idx = np.array([e[0] for e in entradas], dtype=np.int32)
            val = np.array([e[1] for e in entradas], dtype=np.float64)
            self.h.addCol(float(obj), float(lb), float(ub), len(entradas), idx, val)
        else:
            if self._pend:                    # Gurobi necesita update() antes de usar filas recién creadas
                self.m.update()
                self._pend = False
            col = self.gp.Column([e[1] for e in entradas], [self.filas[e[0]] for e in entradas])
            self.vars.append(self.m.addVar(lb=lb, ub=ub, obj=obj, vtype=self.gp.GRB.CONTINUOUS, column=col))
        self.nc += 1
        return self.nc - 1

    def cambiar_coef(self, fila, col, valor):
        """Fija el coeficiente de la columna `col` en la fila `fila` (para completar una fila creada después de la columna)."""
        if self.solver == "highs":
            self.h.changeCoeff(int(fila), int(col), float(valor))
        else:
            self.m.update()
            self._pend = False
            self.m.chgCoeff(self.filas[fila], self.vars[col], float(valor))

    def fijar_cotas(self, col, lb, ub):
        """Cambia las cotas de una columna (el price-and-dive fija rutas con esto)."""
        if self.solver == "highs":
            self.h.changeColBounds(int(col), float(lb), float(ub))
        else:
            self.vars[col].LB = lb
            self.vars[col].UB = ub

    def resolver_lp(self):
        """Resuelve (o re-optimiza) la relajación lineal. Devuelve 'Optimal' o el estado del solver."""
        if self.solver == "highs":
            self.h.setOptionValue("time_limit", INF)
            self.h.run()
            return self.h.modelStatusToString(self.h.getModelStatus())
        self.m.update()
        self.m.optimize()
        return {2: "Optimal", 3: "Infeasible", 4: "Inf_or_Unbd", 5: "Unbounded", 9: "TimeLimit",
                13: "Suboptimal"}.get(self.m.Status, f"Estado {self.m.Status}")

    def objetivo(self):
        if self.solver == "highs":
            return self.h.getInfo().objective_function_value
        return self.m.ObjVal

    def duales(self):
        """Duales de todas las filas (derivada del objetivo respecto del lado derecho)."""
        sg = LP._signo.get(self.solver)
        if sg is None:
            sg = LP.calibrar(self.solver)
        if self.solver == "highs":
            return sg * np.array(self.h.getSolution().row_dual, dtype=float)
        return sg * np.array(self.m.getAttr("Pi", self.filas), dtype=float)

    def valores(self):
        """Valor de todas las columnas en la última solución (después de un resolver_lp / resolver_mip)."""
        if self.solver == "highs":
            return np.array(self.h.getSolution().col_value, dtype=float)
        return np.array(self.m.getAttr("X", self.vars), dtype=float)

    def resolver_mip(self, enteras, binarias, limite_s, gap, inicio=None):
        """Declara enteras / binarias las columnas indicadas y resuelve el MIP.
        `inicio` (solo Gurobi): {columna: 0/1} para una partida parcial de las binarias.
        Devuelve (estado, cota_superior, n_soluciones)."""
        if self.solver == "highs":
            hs = self.hs
            for c in enteras:
                self.h.changeColIntegrality(int(c), hs.HighsVarType.kInteger)
            for c in binarias:
                self.h.changeColIntegrality(int(c), hs.HighsVarType.kInteger)
            self.h.setOptionValue("mip_rel_gap", float(gap))
            self.h.setOptionValue("time_limit", float(limite_s) + float(self.h.getRunTime()))
            self.h.run()
            est = self.h.modelStatusToString(self.h.getModelStatus())
            try:
                cota = self.h.getInfo().mip_dual_bound
            except Exception:
                cota = None
            return est, cota, 1
        G = self.gp.GRB
        for c in enteras:
            self.vars[c].VType = G.INTEGER
        for c in binarias:
            self.vars[c].VType = G.BINARY
        if inicio:
            for c, v in inicio.items():
                self.vars[c].Start = v
        self.m.Params.OutputFlag = 1                   # el log del MIP siempre se muestra
        if "Method" not in self.params_usuario:
            self.m.Params.Method = -1                  # automático para la relajación del MIP
        if "Crossover" not in self.params_usuario:
            self.m.Params.Crossover = -1               # (la barrera sin crossover es solo para el LP maestro)
        self.m.Params.MIPGap = gap
        self.m.Params.TimeLimit = limite_s
        self.m.update()
        self.m.optimize()
        est = {2: "Optimal", 9: "TimeLimit", 3: "Infeasible", 10: "SolutionLimit", 11: "Interrupted",
               13: "Suboptimal"}.get(self.m.Status, f"Estado {self.m.Status}")
        try:
            cota = self.m.ObjBound
        except Exception:
            cota = None
        return est, cota, int(self.m.SolCount)

    @staticmethod
    def calibrar(solver):
        """LP de juguete: max x s.t. x <= 1. El dual verdadero d(obj)/d(rhs) es +1; se guarda el signo que
        entrega el solver para corregirlo en duales()."""
        lp = LP(solver, False, None)
        r = lp.nueva_fila("<", 1.0)
        lp.nueva_col(1.0, 0.0, INF, [(r, 1.0)])
        lp.resolver_lp()
        if solver == "highs":
            crudo = lp.h.getSolution().row_dual[0]
        else:
            crudo = lp.m.getAttr("Pi", lp.filas)[0]
        LP._signo[solver] = 1.0 if crudo > 0 else -1.0
        return LP._signo[solver]


# =============================================================================
# Datos derivados comunes
# =============================================================================
def preparar(datos, par):
    """Datos derivados que usan todas las etapas, devueltos en el diccionario G:
      - discretización: T = 168/delta bloques; tau50/tau70/tau90[f] = bloques entre el despegue de f y el del vuelo
        siguiente según el TAT (50, 70 o 90 min); tau[f] = hueco "libre" (50 min si el destino es técnico, si no 70);
      - tramos sensibles: e_arr[f] (50 min < 70 min en bloques) y f_arr[f] (90 min > 70 min en bloques); EN / FN son los
        tramos que necesitan variante vacío (E) / lleno (F), es decir, los sensibles y los que salen de su destino;
      - Eo[o]: tramos que el operador o puede volar (derechos de tráfico y bloque <= 9 h); cV: costo de operar un vuelo;
      - mant[k] = (aeropuerto, bloque inicial, bloque final) de la ventana de mantenimiento del avión k;
      - freq[f]: frecuencia mínima semanal; SW[p,o,a]: se puede pasar del operador o al p en el aeropuerto a;
      - slots = (operador, tramo, bloque): un posible vuelo; luego se agregan los compuestos y la tabla de arcos.
    """
    delta = par.delta
    T = int(round(HORAS_SEMANA / delta))
    assert abs(T * delta - HORAS_SEMANA) < 1e-9, "delta debe dividir 168"
    tramos = datos["tramos"]
    E = list(tramos)
    A = sorted({a for f in E for a in f})
    ia = {a: i for i, a in enumerate(A)}
    tec = AEROPUERTOS_TECNICOS
    beta = tramos

    def bloques(f, tat_h):
        return max(1, _ceil((beta[f] + tat_h) / delta))

    # bloques que ocupa el avión tras despegar en f hasta poder despegar de nuevo, según el TAT que corresponda
    tau70 = {f: bloques(f, par.tat_h) for f in E}
    tau50 = {f: bloques(f, par.tat_sin_cambio_h) for f in E}
    tau90 = {f: bloques(f, par.tat_lleno_h) for f in E}
    tau = {f: (bloques(f, par.tat_tec_h) if f[1] in tec else tau70[f]) for f in E}   # TAT "libre" (escala técnica: 50)
    # tramos cuyo destino no es técnico y para los que el bloque cambia con la regla de 50 / de 90 min
    e_arr = {f: (f[1] not in tec) and tau50[f] < tau70[f] for f in E}
    f_arr = {f: (f[1] not in tec) and tau90[f] > tau70[f] for f in E}
    dest_e = {f[1] for f in E if e_arr[f]}
    dest_f = {f[1] for f in E if f_arr[f]}
    # tramos que necesitan variante "vacío" (E) o "puede ir lleno" (F): los sensibles y los que salen de su destino
    EN = {g for g in E if e_arr[g] or g[0] in dest_e}
    FN = {g for g in E if f_arr[g] or g[0] in dest_f}
    Eo = {o: [f for f in E if operador_puede(datos, o, *f)] for o in OPS}
    io = {o: i for i, o in enumerate(OPS)}
    flota = datos["flota"]
    aviones = sorted(flota)
    op_av = {k: flota[k][0] for k in aviones}
    Q = {k: flota[k][1] for k in aviones}
    clases = sorted(set(Q.values()))
    cV = {(o, f): datos["costo_h"][o] * beta[f] + datos["tasa"][f[1]] for o in OPS for f in Eo[o]}
    dia = lambda t: int(t * delta // 24)
    bdia = {d: [t for t in range(T) if dia(t) == d] for d in range(7)}
    # mantenimiento (bloques b0..b1 ocupados; el avión vuelve a operar en b1+1)
    mant = {}
    for m in datos["mant"]:
        a = m["aeropuerto"]
        if a not in A or m["avion"] not in flota:
            continue
        assert m["avion"] not in mant, "se asume una ventana por avión"
        b0 = max(0, int(m["ini_h"] // delta))
        b1 = min(T - 2, _ceil(m["fin_h"] / delta) - 1)
        assert b1 >= b0
        mant[m["avion"]] = (a, b0, b1)
    freq = {}
    if par.frecuencias:
        for (a, b), r in datos["dem"].items():
            if r["freq_min"] > 0 and (a, b) in tramos:
                if not any((a, b) in Eo[o] for o in OPS):
                    raise ValueError(f"tramo {a}-{b} con frecuencia mínima y sin operador habilitado")
                freq[(a, b)] = r["freq_min"]
    I = datos["interchange"]
    nO, nA = len(OPS), len(A)
    SW = np.zeros((nO, nO, nA), dtype=bool)        # SW[p,o,a]: se puede pasar de o a p en a
    if par.cambio_operador:
        for a in A:
            for o in OPS:
                for p in OPS:
                    if o != p and I[a][o] == 1 and I[a][p] == 1:
                        SW[io[p], io[o], ia[a]] = True
    # slots de vuelo (o,f,t)
    slots = [(o, f, t) for o in OPS for f in Eo[o] for t in range(T)]
    sid = {s: i for i, s in enumerate(slots)}
    S_cV = np.array([cV[(s[0], s[1])] for s in slots], dtype=float)
    G = dict(delta=delta, T=T, E=E, A=A, ia=ia, io=io, tec=tec, beta=beta, tau=tau, tau50=tau50, tau70=tau70,
             tau90=tau90, e_arr=e_arr, f_arr=f_arr, EN=EN, FN=FN,
             Eo=Eo, cV=cV, dia=dia, bdia=bdia, mant=mant, freq=freq, SW=SW,
             aviones=aviones, op_av=op_av, Q=Q, clases=clases,
             slots=slots, sid=sid, S_cV=S_cV)
    _compuestos(datos, par, G)
    _arcos(G)
    return G


def _commodities(datos, G):
    """Commodities-día h = (origen, destino, día) con demanda diaria > 0 (no hay demanda en PTY ni SID)."""
    out = []
    for (orig, dest), r in datos["dem"].items():
        if orig in G["tec"] or dest in G["tec"] or orig not in G["A"] or dest not in G["A"]:
            continue
        diar = datos["diaria"][(orig, dest)]
        for d in range(7):
            if diar[d] > 1e-9:
                out.append((orig, dest, d, diar[d], r["tarifa_usd_t"]))
    return out


def _compuestos(datos, par, G):
    """Arcos compuestos de carga THROUGH (cadenas de 2..cadena_max vuelos consecutivos del MISMO avión).

    Un compuesto c = (cadena f_1..f_L, operadores o_1..o_L, bloque t_1, variante) es: el avion vuela f_1 en t_1 con
    operador o_1, llega a i_1 y sigue (con la carga a bordo) en f_2 con operador o_2, etc. El operador puede cambiar entre
    vuelos solo en aeropuertos de interchange donde ambos operadores tienen soporte (la carga sigue a bordo). Solo se
    crean para commodities-dia con demanda (OD a->b, dia d con t_1 en d), con caminos simples (sin repetir aeropuerto) y
    sin cruzar el corte semanal (t_L <= T-1).

    Variantes (distintas en el TAT de las escalas intermedias y en la capacidad):
      MIXTA : la carga comparte los vuelos con carga directa (la carga puede cambiar en la escala): TAT 70 min, o 90 si
              llega y sale lleno (modos F,F). Modo por vuelo N o F (F solo en tramos donde la regla de 90 min importa).
      PURA  : el avion va dedicado a la cadena (nada sube ni baja en la escala, solo se reabastece): TAT 50 min en todas
              las escalas, incluso si llega lleno y sale lleno con la MISMA carga (decision del equipo). Solo se crea si
              algun aeropuerto intermedio no tecnico se beneficia (50 min < 70 min, o 50 min < 90 min cuando la mixta
              tendria que esperar 90 min por ir lleno -> lleno). Modos PN / PF (PF puede ir lleno).
    En escalas tecnicas (PTY, SID) el TAT es 50 min en ambas variantes y no hay carga directa en esos aeropuertos
    (no hay demanda con origen o destino alli), asi que la variante MIXTA ya es equivalente a la PURA.
    """
    T, Eo = G["T"], G["Eo"]
    tau, tau50, tau70, tau90, e_arr, f_arr, FN, tec = (G["tau"], G["tau50"], G["tau70"], G["tau90"], G["e_arr"],
                                                       G["f_arr"], G["FN"], G["tec"])
    tramos = datos["tramos"]
    I = datos["interchange"]
    comp = []
    if par.carga_through and par.cadena_max >= 2:
        sal = defaultdict(list)
        for (x, y) in tramos:
            if any((x, y) in Eo[o] for o in OPS):
                sal[x].append(y)
        cache = {}

        def caminos(orig, dest):
            if (orig, dest) in cache:
                return cache[(orig, dest)]
            out = []

            def dfs(a, camino, vistos):
                for y in sal.get(a, []):
                    if y in vistos:
                        continue
                    nuevo = camino + [(a, y)]
                    if y == dest:
                        if len(nuevo) >= 2:
                            out.append(nuevo)
                    elif len(nuevo) < par.cadena_max:
                        dfs(y, nuevo, vistos | {y})
            dfs(orig, [], {orig})
            cache[(orig, dest)] = out
            return out

        cache_op = {}

        def asignaciones(cam):
            key = tuple(cam)
            if key in cache_op:
                return cache_op[key]
            res = [[]]
            for j, f in enumerate(cam):
                nxt = []
                for pref in res:
                    for o in OPS:
                        if f not in Eo[o]:
                            continue
                        if pref:
                            o_prev, i = pref[-1], f[0]
                            if o != o_prev and not (par.cambio_operador and I[i][o_prev] == 1 and I[i][o] == 1):
                                continue
                        nxt.append(pref + [o])
                res = nxt
            cache_op[key] = res
            return res

        cache_var = {}

        def variantes(cam):
            key = tuple(cam)
            if key in cache_var:
                return cache_var[key]
            L = len(cam)
            fn = [g in FN for g in cam]
            out = [(False, tipos) for tipos in product(*[("N", "F") if fn[j] else ("N",) for j in range(L)])]
            # La variante PURA (avión dedicado, la carga no cambia en las escalas: 50 min) solo aporta si en alguna
            # escala intermedia no técnica 50 min es menor que lo que exigiría la variante mixta: 70 min (e_arr) o
            # 90 min si llega y sale lleno (f_arr). Decisión del equipo: lleno->lleno SIN cambio de carga usa 50 min.
            if any((e_arr[cam[j]] or f_arr[cam[j]]) for j in range(L - 1)):
                out.append((True, ("PN",) * L))
                if any(fn):
                    out.append((True, tuple("PF" if fn[j] else "PN" for j in range(L))))
            cache_var[key] = out
            return out

        def hueco(cam, j, tipos, pura):
            """Bloques entre el despegue del vuelo j y el del vuelo j+1 de la cadena."""
            f = cam[j]
            if f[1] in tec:
                return tau[f]
            if pura:
                return tau50[f]
            if tipos[j] == "F" and tipos[j + 1] == "F":
                return tau90[f]
            return tau70[f]

        for (orig, dest, d, D, rev) in _commodities(datos, G):
            for cam in caminos(orig, dest):
                L = len(cam)
                gcomb = [()]
                for _ in range(L - 1):
                    gcomb = [g + (x,) for g in gcomb for x in range(par.through_espera_bloques + 1)]
                fn = [g in FN for g in cam]
                for ops in asignaciones(cam):
                    for (pura, tipos) in variantes(cam):
                        for t1 in G["bdia"][d]:
                            for gs in gcomb:
                                ts = [t1]
                                for j in range(L - 1):
                                    ts.append(ts[-1] + hueco(cam, j, tipos, pura) + gs[j])
                                if ts[-1] > T - 1:
                                    continue
                                sl = [G["sid"][(ops[j], cam[j], ts[j])] for j in range(L)]
                                fL = cam[-1]
                                base = ts[-1] - t1
                                comp.append(dict(
                                    ops=tuple(ops), legs=tuple(cam), ts=tuple(ts), g=gs, h=(orig, dest, d), D=D, rev=rev,
                                    o=ops[0], oL=ops[-1], t1=t1, slots=tuple(sl),
                                    offs=tuple(x - t1 for x in ts), pura=pura, tipos=tuple(tipos),
                                    cap_red=any(fn[j] and tipos[j] in ("N", "PN") for j in range(L)),
                                    tot=base + tau[fL],
                                    tot90=(base + tau90[fL]) if (tipos[-1] in ("F", "PF") and f_arr[fL]) else None,
                                    inter=tuple(cam[j][1] for j in range(L - 1)),
                                    nsw=sum(1 for j in range(L - 1) if ops[j] != ops[j + 1])))
    G["compuestos"] = comp


def _arcos(G):
    """Tabla de arcos de la red de pricing (vuelos simples en cada modo y arcos compuestos).

    Cada arco sale de un nodo (operador, aeropuerto, bloque) desde los estados de TAT que su clase permite
    (ESTADOS_ORIGEN) y llega a un nodo con un estado de TAT:
      N/PN tras el vuelo         -> estado 0 a tau
      E (vacio) tras el vuelo    -> estado 1 a tau50 (solo la siguiente salida E) y estado 0 a tau
      F (lleno) tras el vuelo    -> estado 2 a tau (la siguiente salida no puede ser F) y estado 0 a tau90
    (los estados 1 y 2 solo se crean cuando el bloque cambia: tramos con e_arr / f_arr).
    """
    T, comp, slots = G["T"], G["compuestos"], G["slots"]
    ns = len(slots)
    io, ia = G["io"], G["ia"]
    tau, tau50, tau90, e_arr, f_arr, EN, FN = (G["tau"], G["tau50"], G["tau90"], G["e_arr"], G["f_arr"], G["EN"],
                                              G["FN"])
    Lmax = max([len(c["legs"]) for c in comp], default=1)
    cols = {k: [] for k in ("cls", "o0", "a0", "t", "o1", "a1", "fl", "dur", "nsw", "cid")}
    SL, TY, LAB = [], [], []

    def push(cls, o0, a0, t, o1, a1, fl, dur, sl, ty, cid, nsw, labs):
        for k, v in zip(cols, (cls, o0, a0, t, o1, a1, fl, dur, nsw, cid)):
            cols[k].append(v)
        SL.append(list(sl) + [ns] * (Lmax - len(sl)))
        TY.append(list(ty) + [0] * (Lmax - len(ty)))
        LAB.append(tuple(labs))

    for i, (o, f, t) in enumerate(slots):
        o0, a0, a1 = io[o], ia[f[0]], ia[f[1]]
        push(0, o0, a0, t, o0, a1, 0, tau[f], [i], [0], -1, 0, ("N",))
        if f in EN:
            if e_arr[f]:
                push(1, o0, a0, t, o0, a1, 1, tau50[f], [i], [1], -1, 0, ("E",))
            push(1, o0, a0, t, o0, a1, 0, tau[f], [i], [1], -1, 0, ("E",))
        if f in FN:
            if f_arr[f]:
                push(2, o0, a0, t, o0, a1, 2, tau[f], [i], [2], -1, 0, ("F",))
                push(2, o0, a0, t, o0, a1, 0, tau90[f], [i], [2], -1, 0, ("F",))
            else:
                push(2, o0, a0, t, o0, a1, 0, tau[f], [i], [2], -1, 0, ("F",))
    for ci, c in enumerate(comp):
        o0, a0 = io[c["o"]], ia[c["legs"][0][0]]
        o1, a1 = io[c["oL"]], ia[c["legs"][-1][1]]
        cls = CLASE_SALIDA[c["tipos"][0]]
        ty = [TIPO_PESO[x] for x in c["tipos"]]
        if c["tot90"] is not None:
            push(cls, o0, a0, c["t1"], o1, a1, 2, c["tot"], c["slots"], ty, ci, c["nsw"], c["tipos"])
            push(cls, o0, a0, c["t1"], o1, a1, 0, c["tot90"], c["slots"], ty, ci, c["nsw"], c["tipos"])
        else:
            push(cls, o0, a0, c["t1"], o1, a1, 0, c["tot"], c["slots"], ty, ci, c["nsw"], c["tipos"])
    for k, v in cols.items():
        G["AR_" + k] = np.array(v, dtype=np.int64)
    G["AR_sl"] = np.array(SL, dtype=np.int64).reshape(len(SL), Lmax)
    G["AR_ty"] = np.array(TY, dtype=np.int64).reshape(len(TY), Lmax)
    G["AR_lab"] = LAB
    G["Lmax"] = Lmax
    G["por_t_ar"] = {t: np.where(G["AR_t"] == t)[0] for t in range(T)}
    ll = defaultdict(list)
    for ai in range(len(LAB)):
        ll[(int(G["AR_fl"][ai]), int(G["AR_o1"][ai]), int(G["AR_a1"][ai]))].append(ai)
    G["llegadas_ar"] = {k: np.array(v, dtype=np.int64) for k, v in ll.items()}



# =============================================================================
# Maestro
# =============================================================================
def construir_maestro(datos, par, G):
    """Arma el maestro. Correspondencia con el documento:
      fila_av[k]            M1  una ruta por avión (= 1)
      fila_fr[f], col_sig   M2  frecuencia mínima, con holgura sigma penalizada
      fila_r6[h]            M3  demanda diaria del commodity h
      fs["zq"][q]           M4  z <= aviones cargables (por clase de payload q);   fs["zF"][q]: lo mismo para los F
      fs["mn"]              M5a mínimo de 10 t por vuelo cargado
      fs["cap"]             M5b capacidad del slot (payload por avión cargado; 1 kg menos en vuelos N de tramos sensibles)
      wz_filas, fs["zFz"]   M6a/M6b  la carga through va en vuelos cargados; los que van llenos no son N
      L1, L2, L3[q]         M7/M8  carga through: capacidad y mínimo por avión, solo aviones que activan el compuesto
    Columnas: carga directa q, carga through y (y su w^q), z^q y zF^q enteras. Las rutas lambda se agregan después.

    GENERACIÓN PEREZOSA (par.perezoso, por defecto): al construir solo entran las filas y columnas de los slots con carga
    DIRECTA. Los slots que solo usan cadenas through (con sus filas M4-M6 y sus columnas z, zF) y cada BLOQUE de un
    compuesto (filas L1, L2, L3 y columnas y, w) se crean cuando una ruta generada los necesita (asegurar_slot /
    asegurar_bloque). Es una generación simultánea de columnas y filas ("column-and-row generation", Muter, Birbil y
    Bülbül 2013); mientras un bloque o slot no está en el maestro sus duales son los mínimos factibles ("virtuales"),
    de modo que el pricing y la cota de Lagrange siguen siendo EXACTOS (ver mu_virtual y el documento). Con
    perezoso=False se crea todo de entrada (maestro completo; sirve para verificar que ambos dan lo mismo)."""
    lp = LP(par.solver, par.msg, par.hilos, par.params_gurobi, par.metodo_lp)
    Eo, FN = G["Eo"], G["FN"]
    bdia, clases = G["bdia"], G["clases"]
    tramos = datos["tramos"]
    hd = datos["handling"]
    M = dict(lp=lp, G=G, datos=datos, par=par)

    # --- filas de aviones y frecuencias ---
    fila_av = {k: lp.nueva_fila("=", 1.0) for k in G["aviones"]}
    fila_fr, col_sig = {}, {}
    for f, F in G["freq"].items():
        fila_fr[f] = lp.nueva_fila(">", float(F))
        col_sig[f] = lp.nueva_col(-par.pen_frecuencia, 0.0, INF, [(fila_fr[f], 1.0)])
    por_f = defaultdict(list)
    for i, (o, f, t) in enumerate(G["slots"]):
        if f in fila_fr:
            por_f[f].append(i)
    slots_f = {f: np.array(v, dtype=np.int64) for f, v in por_f.items()}
    M.update(fila_av=fila_av, fila_fr=fila_fr, col_sig=col_sig, slots_f=slots_f, slot_filas={}, wz_filas={}, carga_cols=[],
             col_z={}, col_zF={}, lam=[], firmas=set(), comp_info={}, col_w=[], pend=defaultdict(list), filas_L3=set(),
             act=dict(sid=[], cap=[], mn=[], zq={q: [] for q in clases}, wz={q: [] for q in clases}, sidF=[],
                      zF={q: [] for q in clases}, zFz={q: [] for q in clases}), act_arr=None)

    # --- carga directa (sus slots entran siempre) ---
    comm = _commodities(datos, G)
    fila_r6 = {}
    for (orig, dest, d, D, rev) in comm:
        h = (orig, dest, d)
        r6 = lp.nueva_fila("<", D)
        fila_r6[h] = r6
        if (orig, dest) in tramos:
            for o in OPS:
                if (orig, dest) in Eo[o]:
                    for t in bdia[d]:
                        fs = asegurar_slot(M, (o, (orig, dest), t))
                        # (la cota superior D de la columna está implícita en la fila r6: no se declara, para que los
                        #  duales no dependan de cotas activas)
                        c = lp.nueva_col(rev - hd[o], 0.0, INF, [(r6, 1.0), (fs["cap"], 1.0), (fs["mn"], -1.0)])
                        M["carga_cols"].append((c, "q", h, None, o, t))
    M.update(fila_r6=fila_r6, comm=comm)
    # --- datos vectorizados de los compuestos (para sus duales virtuales y su costo reducido) ---
    comp = G["compuestos"]
    ncomp, ns = len(comp), len(G["slots"])
    Lmax = max([len(c["legs"]) for c in comp], default=1)
    cp_slot = np.full((ncomp, Lmax), ns, dtype=np.int64)          # ns = slot "vacío" (dual 0)
    cp_Nz = np.zeros((ncomp, Lmax), dtype=bool)
    for ci, c in enumerate(comp):
        for j in range(len(c["legs"])):
            cp_slot[ci, j] = c["slots"][j]
            cp_Nz[ci, j] = (c["legs"][j] in FN) and c["tipos"][j] == "N"
    eps = par.eps_no_lleno_t
    M["cp"] = dict(
        slot=cp_slot, Nz=cp_Nz, mixta=np.array([not c["pura"] for c in comp], dtype=bool),
        net=np.array([c["rev"] - hd[c["o"]] for c in comp], dtype=float),
        r6=np.array([fila_r6[c["h"]] for c in comp], dtype=np.int64),
        capq={q: np.array([float(q) - (eps if c["cap_red"] else 0.0) for c in comp], dtype=float) for q in clases})
    M["tamano_base"] = dict(filas=lp.nf, columnas=lp.nc, carga_directa=len(M["carga_cols"]),
                            slots_activos=len(M["slot_filas"]), commodities=len(comm),
                            compuestos_through=ncomp, compuestos_puros=sum(1 for c in comp if c["pura"]),
                            arcos_pricing=len(G["AR_lab"]), tramos_con_variante_vacio=len(G["EN"]),
                            tramos_con_variante_lleno=len(G["FN"]))
    if not par.perezoso:                                           # maestro completo de entrada
        for ci in range(ncomp):
            asegurar_bloque(M, ci)
    return M


def asegurar_slot(M, key):
    """Crea (si no existen) las filas M4-M6 del slot de vuelo `key`=(operador, tramo, bloque) y sus columnas z^q / zF^q,
    y completa en las rutas ya generadas que vuelan ese slot sus coeficientes en esas filas. Devuelve las filas."""
    fs = M["slot_filas"].get(key)
    if fs is not None:
        return fs
    lp, G = M["lp"], M["G"]
    f, FN, clases, eps = key[1], G["FN"], G["clases"], M["par"].eps_no_lleno_t
    fn = f in FN
    fs = dict(cap=lp.nueva_fila("<", 0.0), mn=lp.nueva_fila("<", 0.0), zq={q: lp.nueva_fila("<", 0.0) for q in clases})
    if fn:                             # tramo donde "lleno" importa: variante F con capacidad payload exacto
        fs["zF"] = {q: lp.nueva_fila("<", 0.0) for q in clases}
        fs["zFz"] = {q: lp.nueva_fila("<", 0.0) for q in clases}
    M["slot_filas"][key] = fs
    wz = {q: lp.nueva_fila("<", 0.0) for q in clases}              # sum_c w^q_c - z^q <= 0 (los w llegan con los bloques)
    M["wz_filas"][key] = wz
    for q in clases:                   # z^q: vuelos cargados; zF^q: vuelos cargados que pueden ir al 100 %
        ent = [(fs["cap"], -(float(q) - (eps if fn else 0.0))), (fs["mn"], MIN_TON_VUELO), (fs["zq"][q], 1.0),
               (wz[q], -1.0)]
        if fn:
            ent.append((fs["zFz"][q], -1.0))
        M["col_z"][(key, q)] = lp.nueva_col(0.0, 0.0, INF, ent)
        if fn:
            M["col_zF"][(key, q)] = lp.nueva_col(0.0, 0.0, INF, [(fs["cap"], -eps), (fs["zF"][q], 1.0), (fs["zFz"][q], 1.0)])
    # filas activas (vectores para los duales de pesos_arcos)
    A = M["act"]
    A["sid"].append(G["sid"][key])
    A["cap"].append(fs["cap"])
    A["mn"].append(fs["mn"])
    for q in clases:
        A["zq"][q].append(fs["zq"][q])
        A["wz"][q].append(wz[q])
    if fn:
        A["sidF"].append(G["sid"][key])
        for q in clases:
            A["zF"][q].append(fs["zF"][q])
            A["zFz"][q].append(fs["zFz"][q])
    M["act_arr"] = None
    # las rutas ya generadas que vuelan este slot (cuando todavía no tenía filas) entran con su coeficiente
    for (col, ty, q) in M["pend"].pop(key, []):
        lp.cambiar_coef(fs["zq"][q], col, -1.0)
        if ty == "F" and fn:
            lp.cambiar_coef(fs["zF"][q], col, -1.0)
    return fs


def asegurar_bloque(M, ci):
    """Crea (si no existe) el bloque del compuesto de carga through `ci`: filas L1, L2, L3[q] y columnas y, w^q, más los
    slots que sus vuelos necesitan (variante mixta). Devuelve dict(y, w, L3)."""
    info = M["comp_info"].get(ci)
    if info is not None:
        return info
    lp, G, par = M["lp"], M["G"], M["par"]
    c = G["compuestos"][ci]
    hd, clases, eps = M["datos"]["handling"], G["clases"], par.eps_no_lleno_t
    o1 = c["o"]
    L1, L2 = lp.nueva_fila("<", 0.0), lp.nueva_fila("<", 0.0)
    ent_y = [(M["fila_r6"][c["h"]], 1.0), (L1, 1.0), (L2, -1.0)]
    keys = [(c["ops"][j], c["legs"][j], c["ts"][j]) for j in range(len(c["legs"]))]
    fss = []
    if not c["pura"]:                  # la carga mixta usa la capacidad compartida de cada vuelo
        fss = [asegurar_slot(M, k) for k in keys]
        ent_y += [(fs["cap"], 1.0) for fs in fss]
    # handling una sola vez, al subir la carga (operador del 1er vuelo)
    y = lp.nueva_col(c["rev"] - hd[o1], 0.0, INF, ent_y)           # (cota D implícita en la fila de demanda)
    M["carga_cols"].append((y, "y", c["h"], ci, o1, c["t1"]))
    info = dict(y=y, w={}, L3={})
    for q in clases:
        L3 = lp.nueva_fila("<", 0.0)
        capq = float(q) - (eps if c["cap_red"] else 0.0)
        ent = [(L1, -capq), (L2, float(MIN_TON_VUELO)), (L3, 1.0)]
        if not c["pura"]:
            ent += [(fs["mn"], -float(MIN_TON_VUELO)) for fs in fss]
            ent += [(M["wz_filas"][k][q], 1.0) for k in keys]
            ent += [(fs["zFz"][q], 1.0) for j, fs in enumerate(fss) if "zFz" in fs and c["tipos"][j] == "N"]
        wc = lp.nueva_col(0.0, 0.0, INF, ent)
        info["w"][q], info["L3"][q] = wc, L3
        M["col_w"].append(wc)
        M["filas_L3"].add(L3)
    M["comp_info"][ci] = info
    return info


def coef_columna(M, k, ruta):
    """Coeficientes de la columna lambda_r en las filas del maestro y su costo (compartido con el test de pricing).

    Un vuelo es "cargable" (puede llevar carga compartida) si su modo es N o F; los vuelos E (vacío) y los de
    cadenas puras (PN, PF; carga dedicada) no suman a los aviones cargables del slot. Los slots que todavía no tienen
    filas (no los usa ninguna carga) no aportan coeficientes (agregar_columna los completa si luego se crean)."""
    G, par = M["G"], M["par"]
    ruta.setdefault("cids", [])
    for ci in ruta["cids"]:            # primero los bloques (crean los slots que sus vuelos necesitan)
        asegurar_bloque(M, ci)
    coef = defaultdict(float)
    coef[M["fila_av"][k]] += 1.0
    q = G["Q"][k]
    for (o, f, t, u, ty) in ruta["vuelos"]:
        fs = M["slot_filas"].get((o, f, t))
        if fs is not None:
            if ty in ("N", "F"):
                coef[fs["zq"][q]] -= 1.0
            if ty == "F" and "zF" in fs:
                coef[fs["zF"][q]] -= 1.0
        if f in M["fila_fr"]:
            coef[M["fila_fr"][f]] += 1.0
    for ci in ruta["cids"]:
        coef[asegurar_bloque(M, ci)["L3"][q]] -= 1.0
    costo = sum(G["cV"][(o, f)] for (o, f, t, u, ty) in ruta["vuelos"]) + par.kappa * len(ruta["cambios"])
    return coef, costo


def agregar_columna(M, k, ruta):
    """Agrega una ruta (columna lambda) del avion k al maestro. Crea antes los bloques through que activa; los slots
    que vuela y que aún no tienen filas quedan anotados para completar sus coeficientes cuando se creen."""
    lp = M["lp"]
    ruta.setdefault("cids", [])
    firma = (k, tuple((v[0], v[1], v[2], v[4]) for v in ruta["vuelos"]), tuple(ruta["cambios"]), ruta["o_start"],
             ruta["a_start"], tuple(sorted(ruta["cids"])))
    if firma in M["firmas"]:
        return None
    M["firmas"].add(firma)
    coef, costo = coef_columna(M, k, ruta)
    ruta["costo"] = costo
    # (la cota superior 1 de lambda está implícita en la fila del avión: no se declara, para que los duales sean únicos)
    col = lp.nueva_col(-costo, 0.0, INF, list(coef.items()))
    M["lam"].append(dict(col=col, k=k, ruta=ruta))
    q = M["G"]["Q"][k]
    for (o, f, t, u, ty) in ruta["vuelos"]:
        key = (o, f, t)
        if ty in ("N", "F") and key not in M["slot_filas"]:
            M["pend"][key].append((col, ty, q))
    return col


def rutas_iniciales(M):
    """Una ruta trivial por avión: espera toda la semana en su aeropuerto de mantenimiento y operador original."""
    G = M["G"]
    for k in G["aviones"]:
        if k in G["mant"]:
            a = G["mant"][k][0]
            s0, uend = G["mant"][k][2] + 1, G["mant"][k][1] + G["T"]
        else:
            a = "MIA" if "MIA" in G["ia"] else G["A"][0]
            s0, uend = 0, G["T"]
        agregar_columna(M, k, dict(k=k, o_start=G["op_av"][k], a_start=a, s0=s0, uend=uend,
                                   vuelos=[], cambios=[], valor=0.0))



# =============================================================================
# Pricing: camino más largo (DP exacta) en la red desenrollada de un avión
# =============================================================================
def tabla_pesos(base, eta_q, theta_q):
    """Pesos de slot por modo (filas: N, E, F, puro) para una clase de payload, con la columna extra (relleno) = 0.

    N: -cV - phi_f + eta     (vuelo cargable)
    E: -cV - phi_f           (declarado vacio: no suma a los aviones cargables)
    F: -cV - phi_f + eta + theta   (cargable, puede ir lleno)
    P: -cV - phi_f           (dedicado a una cadena pura)
    """
    z = np.zeros(1)
    return np.stack([np.concatenate([base + eta_q, z]), np.concatenate([base, z]),
                     np.concatenate([base + eta_q + theta_q, z]), np.concatenate([base, z])])


def pesos_de_arcos(G, par, Wt, mu=None):
    """Peso de cada arco de la red de pricing: suma de los pesos de sus vuelos (segun el modo) + mu del compuesto
    activado - kappa * cambios de operador internos."""
    ns1 = Wt.shape[1]
    arcw = Wt.ravel()[G["AR_ty"] * ns1 + G["AR_sl"]].sum(axis=1)
    if mu is not None and len(mu):
        cid = G["AR_cid"]
        arcw = arcw + np.where(cid >= 0, mu[np.maximum(cid, 0)], 0.0)
    return arcw - par.kappa * G["AR_nsw"]


def pricing_avion(G, par, k, arcw, pi_k):
    """Devuelve (mejor_rc, lista de rutas con costo reducido > tol, ordenadas de mayor a menor).

    arcw = peso de cada arco (pesos_de_arcos) para la clase de payload del avion k.
    Estados de TAT por nodo: 0 libre, 1 llego vacio (solo sale un vuelo E), 2 llego lleno (no sale un vuelo F).
    """
    # Red desenrollada del avión: el tiempo u va de s0 (justo después de su mantenimiento) a uend (el mantenimiento de
    # la semana siguiente). Se resuelve una DP por cada operador "de partida" (starts) a la vez (primera dimensión B).
    #   Vpre[b, e, o, a, u]  = mejor valor para estar en (estado de TAT e, operador o, aeropuerto a) al bloque u,
    #                          ANTES de decidir un posible cambio de operador en a
    #   Vpost[b, e, o, a, u] = lo mismo después del cambio de operador (cuesta kappa)
    T, nO, nA = G["T"], len(OPS), len(G["A"])
    io, ia = G["io"], G["ia"]
    hk = io[G["op_av"][k]]
    SW, kap = G["SW"], par.kappa
    con_mant = k in G["mant"]
    if con_mant:
        a_k, b0, b1 = G["mant"][k]
        s0, uend = b1 + 1, b0 + T
        starts = [(o, ia[a_k]) for o in range(nO)]
    else:
        s0, uend = 0, T
        starts = [(hk, a) for a in range(nA)]
    B, U = len(starts), uend + 1
    Vpre = np.full((B, 3, nO, nA, U), -INF)
    Vpost = np.full((B, 3, nO, nA, U), -INF)
    bi = np.arange(B)
    for b, (o, a) in enumerate(starts):
        Vpre[b, 0, o, a, s0] = 0.0
    AR_cls, AR_o0, AR_a0, AR_o1, AR_a1, AR_fl, AR_dur, por_t_ar = (G["AR_cls"], G["AR_o0"], G["AR_a0"], G["AR_o1"],
                                                                   G["AR_a1"], G["AR_fl"], G["AR_dur"], G["por_t_ar"])
    hay_sw = bool(SW.any())
    for u in range(s0, uend + 1):                      # el tiempo avanza: la red no tiene ciclos, un barrido basta
        vp = Vpre[:, :, :, :, u]
        if hay_sw:                                     # cambio de operador en a (de o a p) si ambos tienen interchange
            tmp = np.where(SW[None, None, :, :, :], vp[:, :, None, :, :], -INF)      # (B,3,p,o,a)
            post = np.maximum(vp, tmp.max(axis=3) - kap)
        else:
            post = vp
        Vpost[:, :, :, :, u] = post
        if u == uend:
            break
        # espera de un bloque en el mismo nodo
        if u == T - 1:                                   # el corte semanal solo se cruza en el operador original
            Vpre[:, :, hk, :, u + 1] = np.maximum(Vpre[:, :, hk, :, u + 1], post[:, :, hk, :])
        else:
            Vpre[:, :, :, :, u + 1] = np.maximum(Vpre[:, :, :, :, u + 1], post)
        idx = por_t_ar[u % T]
        if idx.size:
            arr = u + AR_dur[idx]
            ok = arr <= uend
            if u < T:
                ok &= (AR_o1[idx] == hk) | (arr < T)
            sel = idx[ok]
            if sel.size:
                # valor del nodo de partida de cada arco según su clase: N/PN salen de los estados {0,2}; E de {0,1,2};
                # F/PF solo del estado 0 (llegar lleno y salir lleno exige 90 min, que ya está en el estado 0)
                src = np.stack([np.maximum(post[:, 0], post[:, 2]),
                                np.maximum(np.maximum(post[:, 0], post[:, 1]), post[:, 2]),
                                post[:, 0]], axis=1)                                   # (B,3 clases,nO,nA)
                val = src[:, AR_cls[sel], AR_o0[sel], AR_a0[sel]] + arcw[sel][None, :]
                np.maximum.at(Vpre, (bi[:, None], AR_fl[sel][None, :], AR_o1[sel][None, :], AR_a1[sel][None, :],
                                     (u + AR_dur[sel])[None, :]), val)
    # valor final: el ciclo debe cerrar en el nodo de partida, en estado de TAT 0 (libre) -> TAT completo antes del mantenimiento
    fin = np.empty(B)
    for b, (o, a) in enumerate(starts):
        fin[b] = Vpost[b, 0, o, a, uend] if con_mant else Vpre[b, 0, hk, a, uend]
    rc = fin - pi_k
    mejor = float(rc.max())
    orden = [b for b in np.argsort(-rc) if rc[b] > par.tol_rc][:par.cols_por_avion]
    rutas = []
    for b in orden:
        r = _reconstruir(G, par, k, arcw, Vpre, Vpost, b, starts[b], s0, uend, hk, con_mant)
        r["valor"] = float(fin[b])
        rutas.append(r)
    return mejor, rutas


def _reconstruir(G, par, k, arcw, Vpre, Vpost, b, start, s0, uend, hk, con_mant):
    """Recupera la ruta óptima de la DP yendo hacia atrás desde el nodo final: en cada nodo elige la opción (esperar,
    cambio de operador o un arco de vuelo/compuesto) que alcanza el valor guardado. Devuelve el diccionario de la ruta."""
    T, nO = G["T"], len(OPS)
    SW, kap = G["SW"], par.kappa
    A, comp, slots = G["A"], G["compuestos"], G["slots"]
    AR_cls, AR_o0, AR_a0, AR_t, AR_dur, AR_cid, AR_sl, AR_lab = (G["AR_cls"], G["AR_o0"], G["AR_a0"], G["AR_t"],
                                                                 G["AR_dur"], G["AR_cid"], G["AR_sl"], G["AR_lab"])
    llegadas = G["llegadas_ar"]
    o_s, a_s = start
    if con_mant:
        fl, o, a, u, kind = 0, o_s, a_s, uend, "post"
    else:
        fl, o, a, u, kind = 0, hk, a_s, uend, "pre"
    vuelos, cambios, cids = [], [], []
    while True:
        if kind == "post":
            mejor, src = Vpre[b, fl, o, a, u], None
            for o2 in range(nO):
                if SW[o, o2, a]:
                    v = Vpre[b, fl, o2, a, u] - kap
                    if v > mejor:
                        mejor, src = v, o2
            if src is not None:
                cambios.append((A[a], OPS[src], OPS[o], u))
                o = src
            kind = "pre"
        else:
            if u == s0:
                break
            mejor, ch = -INF, None
            if u - 1 >= s0 and not (u - 1 == T - 1 and o != hk):
                mejor, ch = Vpost[b, fl, o, a, u - 1], ("w",)
            for ai in llegadas.get((fl, o, a), ()):
                dur = int(AR_dur[ai])
                u0 = u - dur
                if u0 < s0 or u0 % T != AR_t[ai]:
                    continue
                if u0 < T and u0 + dur >= T and o != hk:
                    continue
                for fl0 in ESTADOS_ORIGEN[int(AR_cls[ai])]:
                    v = Vpost[b, fl0, AR_o0[ai], AR_a0[ai], u0] + arcw[ai]
                    if v > mejor:
                        mejor, ch = v, ("a", int(ai), int(u0), fl0)
            if ch is None:
                raise RuntimeError("reconstrucción inconsistente")
            if ch[0] == "w":
                u -= 1
            else:
                _, ai, u0, fl0 = ch
                cid = int(AR_cid[ai])
                labs = AR_lab[ai]
                if cid < 0:
                    oo, f, t = slots[int(AR_sl[ai][0])]
                    vuelos.append((oo, f, t, u0, labs[0]))
                else:
                    c = comp[cid]
                    L = len(c["legs"])
                    for j in range(L - 1, -1, -1):
                        vuelos.append((c["ops"][j], c["legs"][j], c["ts"][j], u0 + c["offs"][j], labs[j]))
                        if j > 0 and c["ops"][j] != c["ops"][j - 1]:
                            cambios.append((c["inter"][j - 1], c["ops"][j - 1], c["ops"][j], u0 + c["offs"][j]))
                    cids.append(cid)
                fl, o, a, u = fl0, int(AR_o0[ai]), int(AR_a0[ai]), u0
            kind = "post"
    vuelos.reverse()
    cambios.reverse()
    return dict(k=k, o_start=OPS[o_s], a_start=A[a_s], s0=s0, uend=uend, vuelos=vuelos, cambios=cambios,
                cids=sorted(cids))


def _activos(M):
    """Vectores (numpy) con las filas de los slots que ya están en el maestro; se rehacen solo si entró un slot nuevo."""
    if M["act_arr"] is None:
        A, cl = M["act"], M["G"]["clases"]
        ia = lambda v: np.array(v, dtype=np.int64)
        M["act_arr"] = dict(sid=ia(A["sid"]), cap=ia(A["cap"]), mn=ia(A["mn"]), sidF=ia(A["sidF"]),
                            zq={q: ia(A["zq"][q]) for q in cl}, wz={q: ia(A["wz"][q]) for q in cl},
                            zF={q: ia(A["zF"][q]) for q in cl}, zFz={q: ia(A["zFz"][q]) for q in cl})
    return M["act_arr"]


def mu_virtual(M, d, pcap, pmn, pwz, pfz):
    """Dual MÍNIMO FACTIBLE de la activación de cada compuesto (fila L3), por clase de payload q.

    Dados los duales de las filas que no son de bloque (demanda, capacidad, mínimos, wz, zFz), las filas L1, L2 y L3 de un
    compuesto tienen duales (u1, u2, mu) >= 0 que hacen factibles las columnas y (carga through) y w^q:
        y :  rc' - u1 + u2 <= 0                        con rc' = (rev - handling) - dual(demanda) - sum dual(cap)
        w^q: s_q + cap_q*u1 - 10*u2 - mu <= 0          con s_q = 10*sum dual(mn) - sum dual(wz) - sum dual(zFz)
    El mu mínimo es  mu*_q = max(0, s_q + k*rc'),  k = cap_q si rc' > 0 y k = 10 si rc' <= 0 (u2 = max(0, -rc') cuando rc' < 0).
    Se usa ese mu para TODOS los compuestos, estén o no en el maestro: así la cota de Lagrange y el pricing son exactos
    aunque el bloque no exista todavía (un bloque ausente es el mismo problema con duales de bloque en su mínimo)."""
    cp = M["cp"]
    sl, mixta = cp["slot"], cp["mixta"]
    rc = cp["net"] - d[cp["r6"]] - np.where(mixta, pcap[sl].sum(axis=1), 0.0)
    pmn_s = pmn[sl].sum(axis=1)
    mu = {}
    for q in M["G"]["clases"]:
        s_q = 10.0 * pmn_s - pwz[q][sl].sum(axis=1) - (pfz[q][sl] * cp["Nz"]).sum(axis=1)
        s_q = np.where(mixta, s_q, 0.0)
        k = np.where(rc > 0.0, cp["capq"][q], float(MIN_TON_VUELO))
        mu[q] = np.maximum(0.0, s_q + k * rc)
    return mu


def pesos_arcos(M, d):
    """(Pasa los duales del maestro a pesos del pricing.) Peso base de cada slot y duales por clase de payload:
    -cV - phi_f ; eta^q (aviones cargables) ; theta^q (aviones que pueden ir llenos) ; mu^q (activación de compuestos,
    ver mu_virtual). Los slots que aún no están en el maestro tienen duales 0 (el mínimo factible)."""
    G = M["G"]
    ns, cl = len(G["slots"]), G["clases"]
    if len(d) < M["lp"].nf:                       # filas creadas después del último LP (slots nuevos): dual 0
        d = np.concatenate([d, np.zeros(M["lp"].nf - len(d))])
    A = _activos(M)
    base = -G["S_cV"].copy()
    for f, ids in M["slots_f"].items():
        base[ids] += -d[M["fila_fr"][f]]
    pcap, pmn = np.zeros(ns + 1), np.zeros(ns + 1)
    eta = {q: np.zeros(ns) for q in cl}
    theta = {q: np.zeros(ns) for q in cl}
    pwz = {q: np.zeros(ns + 1) for q in cl}
    pfz = {q: np.zeros(ns + 1) for q in cl}
    if len(A["sid"]):
        pcap[A["sid"]], pmn[A["sid"]] = d[A["cap"]], d[A["mn"]]
    for q in cl:
        if len(A["sid"]):
            eta[q][A["sid"]] = d[A["zq"][q]]
            pwz[q][A["sid"]] = d[A["wz"][q]]
        if len(A["sidF"]):
            theta[q][A["sidF"]] = d[A["zF"][q]]
            pfz[q][A["sidF"]] = d[A["zFz"][q]]
    mu = mu_virtual(M, d, pcap, pmn, pwz, pfz)
    return base, eta, theta, mu


def rc_ruta(M, k, ruta, d, mu):
    """Costo reducido de una ruta calculado DESDE SUS COEFICIENTES con los duales d (filas que no son de bloque) y el
    dual virtual mu de sus compuestos: rc = -costo - sum coef_i d_i + sum mu_q(c) (la activación suma +mu). Es
    independiente de la DP (la verifica) y se usa para saber si una columna mejora el LP actual."""
    coef, costo = coef_columna(M, k, ruta)
    L3, q = M["filas_L3"], M["G"]["Q"][k]
    rc = -costo - sum(d[i] * v for i, v in coef.items() if i not in L3 and i < len(d))   # filas nuevas: dual 0
    return rc + sum(mu[q][ci] for ci in ruta["cids"])


def guardar_columnas(M, ruta_archivo):
    """Guarda todas las rutas (columnas lambda) generadas hasta ahora en un JSON, para poder reanudar
    (--columnas-in). Los compuestos through se guardan por su descripción (no por índice) para que el archivo siga
    siendo válido aunque cambie el orden interno."""
    G, par = M["G"], M["par"]
    comp = G["compuestos"]
    cols = []
    for c in M["lam"]:
        r = c["ruta"]
        cols.append(dict(
            k=c["k"], o_start=r["o_start"], a_start=r["a_start"], s0=r["s0"], uend=r["uend"],
            vuelos=[[v[0], list(v[1]), v[2], v[3], v[4]] for v in r["vuelos"]],
            cambios=[list(x) for x in r["cambios"]],
            cids=[[[list(l) for l in comp[ci]["legs"]], list(comp[ci]["ops"]), list(comp[ci]["ts"]),
                   list(comp[ci]["tipos"]), bool(comp[ci]["pura"])] for ci in r.get("cids", [])]))
    firma = dict(delta=par.delta, cadena_max=par.cadena_max, cambio_operador=par.cambio_operador,
                 carga_through=par.carga_through, n_slots=len(G["slots"]), n_compuestos=len(comp),
                 aviones=list(G["aviones"]))
    tmp = str(ruta_archivo) + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(dict(firma=firma, columnas=cols), fh)
    Path(tmp).replace(ruta_archivo)


def cargar_columnas(M, ruta_archivo, log=print):
    """Lee un columnas.json de una corrida anterior y agrega esas rutas al maestro. Verifica que sea de la misma
    instancia y de los mismos parámetros (delta, largo de cadenas, etc.)."""
    G, par = M["G"], M["par"]
    with open(ruta_archivo) as fh:
        d = json.load(fh)
    f0 = d["firma"]
    f1 = dict(delta=par.delta, cadena_max=par.cadena_max, cambio_operador=par.cambio_operador,
              carga_through=par.carga_through, n_slots=len(G["slots"]), n_compuestos=len(G["compuestos"]),
              aviones=list(G["aviones"]))
    if f0 != f1:
        raise ValueError(f"{ruta_archivo} no corresponde a esta instancia/parámetros:\n  archivo: {f0}\n  actual : {f1}")
    idx = {(tuple(tuple(l) for l in c["legs"]), tuple(c["ops"]), tuple(c["ts"]), tuple(c["tipos"]), bool(c["pura"])): i
           for i, c in enumerate(G["compuestos"])}
    nuevas = 0
    for c in d["columnas"]:
        cids = [idx[(tuple(tuple(l) for l in legs), tuple(ops), tuple(ts), tuple(tipos), bool(pura))]
                for (legs, ops, ts, tipos, pura) in c["cids"]]
        ruta = dict(k=c["k"], o_start=c["o_start"], a_start=c["a_start"], s0=c["s0"], uend=c["uend"],
                    vuelos=[(o, tuple(f), t, u, ty) for (o, f, t, u, ty) in c["vuelos"]],
                    cambios=[tuple(x) for x in c["cambios"]], cids=sorted(cids), valor=0.0)
        if agregar_columna(M, c["k"], ruta) is not None:
            nuevas += 1
    log(f"[columnas] {nuevas} rutas nuevas leídas de {ruta_archivo} (total {len(M['lam'])})")


def _indices_cota(M):
    """Filas cuyo lado derecho entra en la cota de Lagrange: frecuencias (>= F) y demandas diarias (<= D). Las demás filas
    (capacidades, mínimos, bloques) tienen lado derecho 0 y la fila del avión se reemplaza por el valor de su mejor ruta."""
    if "cota_idx" not in M:
        idx = list(M["fila_fr"].values()) + list(M["fila_r6"].values())
        M["cota_idx"] = (np.array(idx, dtype=np.int64), np.array([M["lp"].rhs[i] for i in idx], dtype=float))
    return M["cota_idx"]


def generar_columnas(M, log=print, archivo_columnas=None, libres=None, estabilizar=None, limite_s=None,
                     max_iter=None, etiqueta="CG"):
    """Lazo de generación de columnas sobre la relajación lineal del maestro, con suavizado de duales (Wentges).

    En cada iteración: (1) resuelve el LP restringido (re-optimiza desde la base anterior); (2) toma sus duales pi_LP;
    (3) fija el punto de pricing  pi = alfa*pi_centro + (1-alfa)*pi_LP  (alfa = alpha_cg; sin centro o sin estabilizar,
    pi = pi_LP); (4) para cada avión busca por DP la ruta de mayor costo reducido con los pesos de pi (pricing_avion) y
    las agrega (con sus bloques y slots, ver asegurar_*); (5) si ninguna de las columnas nuevas tiene costo reducido > 0
    con pi_LP ("misprice") baja alfa (1 - k*(1-alfa)) y repite el pricing sin volver a resolver el LP, hasta alfa = 0
    (pricing exacto con pi_LP); (6) cota de Lagrange en pi:
          L(pi) = sum_{frecuencias y demandas} rhs_i * pi_i + sum_k (mejor valor de ruta del avión k con pi),
    válida para cualquier pi factible (las combinaciones convexas de duales factibles lo son), y el centro pasa a ser el
    pi con la menor cota. Termina cuando con alfa = 0 no hay rutas nuevas (el LP completo está resuelto), cuando
    (cota - LP)/LP <= gap_cg, o por tiempo / iteraciones.

    libres: aviones cuyo pricing se corre (None = todos). Si hay aviones fijados (price-and-dive) no se estabiliza ni se
    usa la cota. Si `archivo_columnas` está dado, se guardan las columnas cada 20 iteraciones (reanudar con --columnas-in).
    """
    G, par, lp = M["G"], M["par"], M["lp"]
    estab = par.estabilizar if estabilizar is None else estabilizar
    libres = list(G["aviones"]) if libres is None else list(libres)
    completa = len(libres) == len(G["aviones"])
    limite = par.limite_cg_s if limite_s is None else limite_s
    nmax = par.max_iter if max_iter is None else max_iter
    idx_c, rhs_c = _indices_cota(M)
    t0 = time.time()
    hist, centro, mejor_cota = [], None, INF
    motivo = "iteraciones" if nmax > 0 else "sin generación (max-iter 0)"
    convergio = False
    alpha0 = par.alpha_cg if (estab and completa) else 0.0
    for it in range(nmax):
        t1 = time.time()
        est = lp.resolver_lp()
        t_lp = time.time() - t1
        if est != "Optimal":
            motivo = f"el LP no quedó óptimo ({est})"
            log(f"[{etiqueta} {it:3d}] ADVERTENCIA: {motivo}; se detiene la generación de columnas")
            break
        obj = lp.objetivo()
        d = lp.duales()
        nuevas, utiles, mis, alpha = 0, 0, 0, (alpha0 if centro is not None else 0.0)
        mu_lp = None
        t2 = time.time()
        while True:
            if alpha > 0.0:
                c = centro if len(centro) == len(d) else np.concatenate([centro, np.zeros(len(d) - len(centro))])
                pi = alpha * c + (1.0 - alpha) * d
            else:
                pi = d
            base, eta, theta, mu = pesos_arcos(M, pi)
            arcw_q = {q: pesos_de_arcos(G, par, tabla_pesos(base, eta[q], theta[q]), mu[q]) for q in G["clases"]}
            fin_tot, cand = 0.0, []
            for k in libres:
                pi_k = pi[M["fila_av"][k]]
                mejor, rutas = pricing_avion(G, par, k, arcw_q[G["Q"][k]], pi_k)
                fin_tot += mejor + pi_k                       # mejor valor de ruta (sin el dual del avión)
                cand += [(k, r) for r in rutas]
            if completa:
                cota = float(rhs_c @ pi[idx_c]) + fin_tot
                if cota < mejor_cota:
                    mejor_cota, centro = cota, np.array(pi, dtype=float)
            nu = ut = 0
            if alpha > 0.0 and mu_lp is None:
                mu_lp = pesos_arcos(M, d)[3]
            for k, r in cand:
                if agregar_columna(M, k, r) is not None:
                    nu += 1
                    if alpha == 0.0 or rc_ruta(M, k, r, d, mu_lp) > par.tol_rc:
                        ut += 1
            nuevas += nu
            utiles += ut
            if ut > 0 or alpha == 0.0:
                break
            mis += 1
            alpha = max(0.0, 1.0 - mis * (1.0 - alpha0))
        hist.append((it, obj, mejor_cota if completa else None, nuevas, time.time() - t0))
        cota_txt = f"  cota={mejor_cota:,.1f}" if completa else ""
        log(f"[{etiqueta} {it:3d}] LP={obj:,.1f}{cota_txt}  alfa={alpha:.1f} misprice={mis}  nuevas={nuevas}  "
            f"cols={len(M['lam'])}  filas={lp.nf}  t_lp={t_lp:.0f}s  t_pricing={time.time() - t2:.0f}s  "
            f"t={time.time() - t0:.0f}s")
        if archivo_columnas and completa and it % 20 == 19:
            guardar_columnas(M, archivo_columnas)
        if nuevas == 0:
            motivo, convergio = "convergió (no hay rutas con costo reducido positivo)", True
            break
        if completa and par.gap_cg > 0 and mejor_cota - obj <= par.gap_cg * max(abs(obj), 1.0):
            motivo = f"brecha de Lagrange <= {par.gap_cg:.3%}"
            break
        if time.time() - t0 > limite:
            motivo = "límite de tiempo"
            break
    # LP final con TODAS las columnas (la última iteración pudo agregar columnas sin re-optimizar)
    est = lp.resolver_lp()
    obj_final = lp.objetivo() if est == "Optimal" else (hist[-1][1] if hist else 0.0)
    cota_fin = mejor_cota if (completa and mejor_cota < INF) else None
    if completa:
        M["obj_lp"], M["hist_cg"], M["cg_motivo"] = obj_final, hist, motivo
        M["cg_convergio"] = convergio
        M["cota_lagr"] = cota_fin
    log(f"[{etiqueta} fin] motivo: {motivo}; LP final={obj_final:,.1f}; "
        f"cota={'-' if cota_fin is None else format(cota_fin, ',.1f')}; columnas={len(M['lam'])}; filas={lp.nf}; "
        f"{time.time() - t0:.0f}s")
    return hist


def price_and_dive(M, log=print):
    """Heurística de cierre entero (price-and-dive; Barnhart et al. 1998, Joncour et al. 2010, Sadykov et al. 2019).

    Parte del LP ya resuelto. En cada ronda: (1) fija la mejor ruta de los aviones cuyo valor LP es >= dive_umbral (al
    menos dive_min_fijar aviones; si se acaba limite_dive_s, todos los que quedan); (2) con los aviones restantes libres,
    corre generación de columnas (sin estabilizar) con la carga que quedó disponible, para que las rutas nuevas se
    ajusten a lo ya fijado; (3) repite. Al final todos los aviones tienen una ruta y el LP deja la carga continua óptima.
    Es una heurística: no garantiza el óptimo ni usa backtracking. Devuelve la partida para el MIP final
    (solución del dive) y un resumen; las cotas de las rutas quedan como estaban."""
    G, par, lp = M["G"], M["par"], M["lp"]
    t0 = time.time()
    libres, fijas, ronda = list(G["aviones"]), {}, 0
    obj0 = lp.objetivo()
    while libres:
        ronda += 1
        por_av = defaultdict(list)
        for c in M["lam"]:
            por_av[c["k"]].append(c["col"])
        x = lp.valores()
        mejor = {k: max(por_av[k], key=lambda c: x[c]) for k in libres}
        val = {k: float(x[mejor[k]]) for k in libres}
        agotado = (time.time() - t0) > par.limite_dive_s
        elegir = list(libres) if agotado else [k for k in libres if val[k] >= par.dive_umbral]
        if not agotado and len(elegir) < min(par.dive_min_fijar, len(libres)):
            elegir = sorted(libres, key=lambda k: -val[k])[:min(par.dive_min_fijar, len(libres))]
        for k in elegir:
            for c in por_av[k]:
                if c == mejor[k]:
                    lp.fijar_cotas(c, 1.0, INF)
                else:
                    lp.fijar_cotas(c, 0.0, 0.0)
            fijas[k] = mejor[k]
        libres = [k for k in libres if k not in fijas]
        log(f"[dive {ronda}] fija {len(elegir)} avión(es) {', '.join(elegir)} (valor LP desde {min(val[k] for k in elegir):.2f}"
            f"{'; tiempo agotado: se fija el resto' if agotado else ''}); libres={len(libres)}; t={time.time() - t0:.0f}s")
        if libres:
            generar_columnas(M, log, None, libres=libres, estabilizar=False, limite_s=par.dive_cg_s,
                             max_iter=par.dive_max_iter, etiqueta=f"dive {ronda}")
        else:
            lp.resolver_lp()
    obj_dive = lp.objetivo()
    inicio = {c["col"]: (1.0 if fijas.get(c["k"]) == c["col"] else 0.0) for c in M["lam"]}
    for c in M["lam"]:                                        # se devuelven las cotas originales para el MIP final
        lp.fijar_cotas(c["col"], 0.0, INF)
    log(f"[dive fin] {ronda} ronda(s); objetivo con todas las rutas fijas (carga continua) = {obj_dive:,.1f} "
        f"(LP sin fijar = {obj0:,.1f}); columnas={len(M['lam'])}; {time.time() - t0:.0f}s")
    return inicio, dict(rondas=ronda, obj_dive_lp=obj_dive, obj_lp_antes=obj0, tiempo_s=time.time() - t0)


def resolver_entero(M, log=print, inicio=None):
    """MIP final sobre las columnas generadas (price-and-branch heurístico): lambda binarias; z, zF y w enteras.
    Con Gurobi parte de una solución inicial: la del price-and-dive si se pasa `inicio` ({columna: 0/1}); si no, para
    cada avión, la ruta con mayor valor en el LP final."""
    lp, par = M["lp"], M["par"]
    lam = [c["col"] for c in M["lam"]]
    enteras = list(M["col_z"].values()) + list(M["col_zF"].values()) + list(M["col_w"])
    if inicio is None and par.inicio_mip and lp.solver == "gurobi":
        xlp = lp.valores()                      # solución del LP final (generar_columnas lo deja resuelto)
        mejor = {}
        for c in M["lam"]:
            v = xlp[c["col"]]
            if c["k"] not in mejor or v > mejor[c["k"]][0]:
                mejor[c["k"]] = (v, c["col"])
        elegidas = {col for _, col in mejor.values()}
        inicio = {c["col"]: (1.0 if c["col"] in elegidas else 0.0) for c in M["lam"]}
    if not par.inicio_mip:
        inicio = None
    log(f"[MIP] {len(lam)} rutas (binarias) y {len(enteras)} variables enteras; límite {par.t_mip:.0f}s, brecha {par.gap_mip:.2%}"
        f"{'; con partida' if inicio else ''}")
    t0 = time.time()
    est, cota, nsol = lp.resolver_mip(enteras, lam, par.t_mip, par.gap_mip, inicio)
    if nsol == 0:
        raise RuntimeError(f"el MIP terminó sin solución entera ({est}). Aumenta --t-mip o usa "
                           f"--params-gurobi \"MIPFocus=1\"; las columnas están en columnas.json (--columnas-in).")
    M["estado_mip"], M["cota_mip"] = est, cota
    x = lp.valores()
    M["x"] = x
    log(f"[MIP] {est}  obj={lp.objetivo():,.1f}  cota={cota}  ({time.time() - t0:.0f}s)")
    return est



# =============================================================================
# Extracción, chequeos y KPI
# =============================================================================
def rutas_elegidas(M):
    x = M["x"]
    sel = {}
    for c in M["lam"]:
        if x[c["col"]] > 0.5:
            sel[c["k"]] = c["ruta"]
    return sel


def _hueco_requerido(G, f, ty_prev, ty_sig, enlace):
    """Bloques mínimos entre el despegue de f y el del vuelo siguiente, según los modos declarados (verificación
    independiente del hueco que usa el pricing)."""
    if f[1] in G["tec"]:
        return G["tau"][f]
    if enlace == "pura":
        return G["tau50"][f]
    if ty_prev == "E" and ty_sig == "E":
        return G["tau50"][f]
    if ty_prev in ("F", "PF") and ty_sig in ("F", "PF"):
        return G["tau90"][f]
    return G["tau70"][f]


def chequear_ruta(G, datos, k, ruta):
    """Verificación independiente de que la ruta cumple las reglas semanales del avión k."""
    f = []
    T = G["T"]
    hk = G["op_av"][k]
    I = datos["interchange"]
    capa, aer = ruta["o_start"], ruta["a_start"]
    vs = [tuple(v) for v in ruta["vuelos"]]
    # activaciones de carga through: vuelos consecutivos del mismo avion (cadena), con los cambios de operador esperados
    usados = Counter()
    enlace = {}                         # u del vuelo j -> 'pura'/'mixta' si enlaza con el vuelo j+1 de una activacion
    for ci in ruta.get("cids", []):
        c = G["compuestos"][ci]
        L = len(c["legs"])
        primero = (c["ops"][0], c["legs"][0], c["ts"][0], c["tipos"][0])
        ok = False
        for u in [v[3] for v in vs if (v[0], v[1], v[2], v[4]) == primero]:
            esperado = [(c["ops"][j], c["legs"][j], c["ts"][j], u + c["offs"][j], c["tipos"][j]) for j in range(L)]
            if any(e not in vs for e in esperado):
                continue
            fin = u + c["offs"][-1]
            entre = [x for x in vs if u < x[3] < fin and x not in esperado]
            cambios_esp = sorted((c["inter"][j - 1], c["ops"][j - 1], c["ops"][j], u + c["offs"][j])
                                 for j in range(1, L) if c["ops"][j] != c["ops"][j - 1])
            cambios_real = sorted(x for x in ruta["cambios"] if u < x[3] <= fin)
            if not entre and cambios_esp == cambios_real:
                ok = True
                for j, e in enumerate(esperado):
                    usados[e] += 1
                    if j < L - 1:
                        enlace[e[3]] = "pura" if c["pura"] else "mixta"
                break
        if not ok:
            f.append(f"{k}: activación through {c['legs']} no corresponde a vuelos consecutivos del avión")
    for fl, n in usados.items():
        if n > 1:
            f.append(f"{k}: el vuelo {fl} participa en {n} activaciones through (debe ser a lo más 1)")
    for v in vs:
        if v[4] in ("PN", "PF") and v not in usados:
            f.append(f"{k}: vuelo {v[1]} en modo {v[4]} fuera de una cadena through pura")
        if v[4] == "E" and v[1] not in G["EN"]:
            f.append(f"{k}: vuelo {v[1]} declarado vacío (E) en un tramo sin variante E")
        if v[4] == "F" and v[1] not in G["FN"]:
            f.append(f"{k}: vuelo {v[1]} declarado lleno (F) en un tramo sin variante F")
    eventos = sorted([(u, 0, ("s", a, o1, o2)) for (a, o1, o2, u) in ruta["cambios"]] +
                     [(v[3], 1, ("v",) + v) for v in vs], key=lambda e: (e[0], e[1]))
    prev = None                         # (u, f, modo) del vuelo anterior
    capa_corte = None
    for (u, _, e) in eventos:
        if u >= T and capa_corte is None:
            capa_corte = capa
        if u < ruta["s0"] or u > ruta["uend"]:
            f.append(f"{k}: evento fuera de la ventana [{ruta['s0']},{ruta['uend']}]")
        if e[0] == "s":
            _, a, o1, o2 = e
            if a != aer or o1 != capa:
                f.append(f"{k}: cambio de operador inconsistente en {a}")
            if not (I[a][o1] == 1 and I[a][o2] == 1):
                f.append(f"{k}: interchange no habilitado en {a} ({o1}->{o2})")
            capa = o2
        else:
            _, o, fl, t, _, ty = e
            if o != capa:
                f.append(f"{k}: vuelo {fl} con operador {o} pero vigente {capa}")
            if fl[0] != aer:
                f.append(f"{k}: vuelo {fl} no sale de {aer}")
            if not operador_puede(datos, o, *fl):
                f.append(f"{k}: {o} no puede volar {fl}")
            if u % T != t:
                f.append(f"{k}: bloque inconsistente {fl}")
            if prev is None:
                if u < ruta["s0"]:
                    f.append(f"{k}: vuelo {fl} sale antes del inicio del ciclo")
            else:
                req = _hueco_requerido(G, prev[1], prev[2], ty, enlace.get(prev[0]))
                if u < prev[0] + req:
                    f.append(f"{k}: vuelo {fl}@{u} sale antes de cumplir el TAT tras {prev[1]}@{prev[0]} "
                             f"(modos {prev[2]}->{ty}, hueco requerido {req} bloques)")
            prev = (u, fl, ty)
            aer = fl[1]
    if capa_corte is None:
        capa_corte = capa
    if capa_corte != hk:
        f.append(f"{k}: operador {capa_corte} al cruzar el corte semanal (original {hk})")
    if aer != ruta["a_start"] or capa != ruta["o_start"]:
        f.append(f"{k}: la rotación no cierra (termina en {aer}/{capa}, parte en {ruta['a_start']}/{ruta['o_start']})")
    libre_desde = ruta["s0"] if prev is None else prev[0] + G["tau"][prev[1]]
    if libre_desde > ruta["uend"]:
        f.append(f"{k}: la rotación invade su ventana de mantenimiento / el fin del ciclo")
    if k in G["mant"] and ruta["a_start"] != G["mant"][k][0]:
        f.append(f"{k}: no está en su aeropuerto de mantenimiento")
    return f


def repartir_carga(M):
    """Desagrega la carga del maestro en vuelos concretos de aviones concretos (reparto exacto).

    1) Carga THROUGH: cada compuesto activado por n aviones se asigna a w de ellos (w^q_c por clase), con
       entre 10 t y su capacidad por avion; la MISMA carga viaja en todos los vuelos de la cadena. Los aviones de una
       cadena PURA (dedicados) no llevan otra carga.
    2) Carga restante de cada slot (directa): los z^q aviones cargados incluyen a los aviones con through compartido;
       los demás se eligen entre los aviones "cargables" del slot (modo N o F; primero los F) y reciben 10 t; el resto se
       llena con la capacidad residual de los aviones cargados (payload en modo F o en tramos sin variante F;
       payload - 1 kg en modo N de un tramo con variante F).
    """
    G, x, par = M["G"], M["x"], M["par"]
    comp, clases, Q, FN = G["compuestos"], G["clases"], G["Q"], G["FN"]
    eps = par.eps_no_lleno_t
    sel = rutas_elegidas(M)
    en_slot, act = defaultdict(list), defaultdict(list)
    for k, r in sel.items():
        for (o, f, t, u, ty) in r["vuelos"]:
            en_slot[(o, f, t)].append((k, ty))
        for ci in r.get("cids", []):
            act[ci].append(k)
    fallas = []
    carga_thr = defaultdict(float)             # (k,o,f,t) -> t de carga through compartida
    thr_av = defaultdict(set)                  # (o,f,t) -> aviones con through compartido en ese slot
    carga_ded = defaultdict(float)             # (k,o,f,t) -> t de carga de cadenas puras
    thr_info = {}                              # (k,o,f,t) -> (compuesto, t por avion) para el chequeo de TAT
    for ci, info in M["comp_info"].items():
        Y = x[info["y"]]
        if Y < TOL_T:
            continue
        c = comp[ci]
        elegidos = []
        for q in clases:
            nw = int(round(x[info["w"][q]]))
            cand = [k for k in act[ci] if Q[k] == q and k not in elegidos]
            if nw > len(cand):
                fallas.append(f"through {c['legs']}: {nw} aviones de clase {q} y solo {len(cand)} activan el compuesto")
            elegidos += cand[:nw]
        if not elegidos:
            fallas.append(f"through {c['legs']}: {Y:.1f} t sin avión asignado")
            continue
        capk = lambda k: Q[k] - (eps if c["cap_red"] else 0.0)
        asig = {k: float(MIN_TON_VUELO) for k in elegidos}
        resto = Y - MIN_TON_VUELO * len(elegidos)
        if resto < -1e-4:
            fallas.append(f"through {c['legs']}: {Y:.1f} t < 10 t por avión")
        for k in sorted(elegidos, key=lambda kk: -capk(kk)):
            add = min(capk(k) - MIN_TON_VUELO, max(resto, 0.0))
            asig[k] += add
            resto -= add
        if resto > 1e-4:
            fallas.append(f"through {c['legs']}: exceso de {resto:.2f} t sobre la capacidad")
        keys = [(c["ops"][j], c["legs"][j], c["ts"][j]) for j in range(len(c["legs"]))]
        for k, v in asig.items():
            for key in keys:
                thr_info[(k,) + key] = (ci, v)
                if c["pura"]:
                    carga_ded[(k,) + key] += v
                else:
                    carga_thr[(k,) + key] += v
                    thr_av[key].add(k)
    # --- 2) carga no through por slot ---
    carga_slot = defaultdict(float)
    for (c_, tipo, h, i, o, t) in M["carga_cols"]:
        if x[c_] > TOL_T and tipo == "q":
            carga_slot[(o, (h[0], h[1]), t)] += x[c_]
    por_vuelo = dict(carga_ded)
    for key in set(carga_slot) | set(thr_av):
        N = carga_slot.get(key, 0.0)
        fn = key[1] in FN
        thr = thr_av.get(key, set())
        cargables = {k: ty for (k, ty) in en_slot.get(key, []) if ty in ("N", "F")}
        for k in thr:
            if k not in cargables:
                fallas.append(f"slot {key}: avión {k} con through compartido no es cargable")
        extra = []
        for q in clases:
            nz = int(round(x[M["col_z"][(key, q)]])) if (key, q) in M["col_z"] else 0
            need = nz - sum(1 for k in thr if Q[k] == q)
            cand = sorted([k for k, ty in cargables.items() if Q[k] == q and k not in thr],
                          key=lambda kk: (0 if cargables[kk] == "F" else 1, kk))
            if need > len(cand) or need < 0:
                fallas.append(f"slot {key}: aviones cargados inconsistentes (clase {q})")
            extra += cand[:max(need, 0)]
        capk = lambda k: Q[k] - (eps if (fn and cargables.get(k) == "N") else 0.0)
        carga = {k: carga_thr[(k,) + key] for k in thr}
        for k in extra:
            carga[k] = float(MIN_TON_VUELO)
        if N > 1e-6 and not carga:
            fallas.append(f"slot {key}: {N:.1f} t sin vuelo cargado")
            continue
        resto = N - MIN_TON_VUELO * len(extra)
        if resto < -1e-4:
            fallas.append(f"slot {key}: {N:.1f} t no alcanzan los 10 t por vuelo cargado")
        for k in sorted(carga, key=lambda kk: -capk(kk)):
            add = min(capk(k) - carga[k], max(resto, 0.0))
            carga[k] += add
            resto -= add
        if resto > 1e-4:
            fallas.append(f"slot {key}: exceso de {resto:.2f} t sobre la capacidad")
        for k, v in carga.items():
            por_vuelo[(k,) + key] = v
    M["thr_info"] = thr_info
    return por_vuelo, fallas


def chequear_carga(M, por_vuelo):
    """Verificación independiente sobre la carga ya repartida por avión y vuelo."""
    G, x, par = M["G"], M["x"], M["par"]
    eps = par.eps_no_lleno_t
    f = []
    modo = {}
    for k, r in rutas_elegidas(M).items():
        for (o, fl, t, u, ty) in r["vuelos"]:
            modo[(k, o, fl, t)] = ty
    for (k, o, fl, t), v in por_vuelo.items():
        ty = modo.get((k, o, fl, t))
        if ty is None:
            f.append(f"{k} {fl}@{t}: carga en un vuelo que el avión no opera")
            continue
        if v > G["Q"][k] + 1e-6:
            f.append(f"{k} {fl}@{t}: {v:.4f} t excede el payload {G['Q'][k]}")
        if ty in ("N", "PN") and fl in G["FN"] and v > G["Q"][k] - eps + 1e-6:
            f.append(f"{k} {fl}@{t}: {v:.4f} t va lleno pero el vuelo se declaró no lleno (modo {ty})")
        if ty == "E" and v > 1e-9:
            f.append(f"{k} {fl}@{t}: vuelo declarado vacío (E) lleva {v:.2f} t")
        if 1e-9 < v < MIN_TON_VUELO - 1e-4:
            f.append(f"{k} {fl}@{t}: {v:.2f} t < mínimo {MIN_TON_VUELO}")
    # conservación: lo repartido por slot = carga directa + through (compartido y dedicado) de ese slot
    esperado = defaultdict(float)
    for (c_, tipo, h, i, o, t) in M["carga_cols"]:
        if x[c_] <= TOL_T:
            continue
        if tipo == "y":
            c = G["compuestos"][i]
            for j in range(len(c["legs"])):
                esperado[(c["ops"][j], c["legs"][j], c["ts"][j])] += x[c_]
        else:
            esperado[(o, (h[0], h[1]), t)] += x[c_]
    real = defaultdict(float)
    for (k, o, fl, t), v in por_vuelo.items():
        real[(o, fl, t)] += v
    for key in set(esperado) | set(real):
        if abs(esperado.get(key, 0.0) - real.get(key, 0.0)) > 1e-3:
            f.append(f"slot {key}: reparto {real.get(key, 0.0):.2f} t vs maestro {esperado.get(key, 0.0):.2f} t")
    return f


def chequear_tat_real(M, por_vuelo):
    """Verificación independiente del TAT EN HORAS con la carga ya repartida por avión (no usa bloques ni modos):
    50 min si el destino es técnico o si el avión no cambia su carga (ambos vuelos vacíos, o ambos llevan solo la misma
    carga through); 90 min si llega lleno y sale lleno; 70 min en los demás casos."""
    G, par = M["G"], M["par"]
    delta, beta, tec, Q = G["delta"], G["beta"], G["tec"], G["Q"]
    thr = M.get("thr_info", {})
    fallas = []
    for k, r in rutas_elegidas(M).items():
        vs = sorted((tuple(v) for v in r["vuelos"]), key=lambda v: v[3])
        for a, b in zip(vs, vs[1:]):
            (o1, f1, t1, u1, _), (o2, f2, t2, u2, _) = a, b
            v1, v2 = por_vuelo.get((k, o1, f1, t1), 0.0), por_vuelo.get((k, o2, f2, t2), 0.0)
            i1, i2 = thr.get((k, o1, f1, t1)), thr.get((k, o2, f2, t2))
            if f1[1] in tec:
                req, regla = par.tat_tec_h, "escala técnica"
            elif v1 < 1e-9 and v2 < 1e-9:
                req, regla = par.tat_sin_cambio_h, "vacío -> vacío"
            elif (i1 and i2 and i1[0] == i2[0] and abs(v1 - i1[1]) < 1e-6 and abs(v2 - i2[1]) < 1e-6):
                req, regla = par.tat_sin_cambio_h, "misma carga through, nada sube ni baja"
            elif v1 >= Q[k] - 1e-6 and v2 >= Q[k] - 1e-6:
                req, regla = par.tat_lleno_h, "llega lleno y sale lleno"
            else:
                req, regla = par.tat_h, "caso general"
            hueco_h = (u2 - u1) * delta - beta[f1]
            if hueco_h < req - 1e-9:
                fallas.append(f"{k}: TAT {hueco_h * 60:.0f} min < {req * 60:.0f} min ({regla}) entre {f1}@{u1} y {f2}@{u2}")
    return fallas


def solucion_para_kpis(M, por_vuelo):
    """Arma (vuelos, manifiesto) en el formato de kpis.py a partir del maestro resuelto y del reparto por avión."""
    G, x = M["G"], M["x"]
    vuelos = []
    for k, r in rutas_elegidas(M).items():
        for (o, f, t, u, ty) in r["vuelos"]:
            vuelos.append(dict(avion=k, operador=o, origen=f[0], destino=f[1], carga_t=por_vuelo.get((k, o, f, t), 0.0),
                               payload_t=G["Q"][k], salida_h=(u % G["T"]) * G["delta"], modo=ty))
    manifiesto = []
    for (c_, tipo, h, i, o, t) in M["carga_cols"]:
        q = x[c_]
        if q <= TOL_T:
            continue
        if tipo == "q":
            manifiesto.append(dict(origen=h[0], destino=h[1], dia=h[2], ton=q, tramos=((h[0], h[1]),),
                                   op_embarque=o, cambia_operador=False))
        elif tipo == "y":
            c = G["compuestos"][i]
            manifiesto.append(dict(origen=h[0], destino=h[1], dia=h[2], ton=q, tramos=tuple(c["legs"]),
                                   op_embarque=c["ops"][0], cambia_operador=c["nsw"] > 0))
    return vuelos, manifiesto


def kpis_y_chequeos(M):
    from kpis import calcular_kpis
    G, datos, par, x = M["G"], M["datos"], M["par"], M["x"]
    sel = rutas_elegidas(M)
    holg = {f: x[c] for f, c in M["col_sig"].items() if x[c] > 1e-6}
    fallas = []
    if len(sel) != len(G["aviones"]):
        fallas.append("no todos los aviones tienen ruta")
    for k, r in sel.items():
        fallas += chequear_ruta(G, datos, k, r)
    cnt = Counter()
    for k, r in sel.items():
        for v in r["vuelos"]:
            cnt[v[1]] += 1
    for f, F in G["freq"].items():
        if cnt[f] < F:
            fallas.append(f"frecuencia {f}: {cnt[f]} < {F}")
    por_vuelo, f2 = repartir_carga(M)
    fallas += f2
    fallas += chequear_carga(M, por_vuelo)
    fallas += chequear_tat_real(M, por_vuelo)
    vuelos, manifiesto = solucion_para_kpis(M, por_vuelo)
    kpi = calcular_kpis(datos, vuelos, manifiesto)
    # consistencia contable: el margen recalculado desde la solución debe igualar el objetivo del maestro
    # el objetivo del maestro = margen - pen_frecuencia * (holguras de frecuencia); con holguras 0 es igual al margen
    obj = M["lp"].objetivo() + par.pen_frecuencia * sum(holg.values())
    if abs(kpi["margen_neto_usd"] - obj) > 1.0:
        fallas.append(f"margen recalculado {kpi['margen_neto_usd']:,.2f} != objetivo del maestro {obj:,.2f}")
    kpi["holguras_frecuencia"] = sum(holg.values())
    kpi["frecuencias_cumplidas"] = f"{sum(1 for f, F in G['freq'].items() if cnt[f] >= F)}/{len(G['freq'])}"
    M["solucion"] = (vuelos, manifiesto)
    return kpi, fallas, por_vuelo


def exportar(res, M, por_vuelo, salida):
    d = Path(salida)
    d.mkdir(parents=True, exist_ok=True)
    G = M["G"]
    vuelos, manifiesto = M["solucion"]
    with open(d / "itinerario.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["avion", "operador", "origen", "destino", "salida_h", "llegada_h", "carga_t", "modo"])
        for v in sorted(vuelos, key=lambda z: (z["avion"], z["salida_h"])):
            w.writerow([v["avion"], v["operador"], v["origen"], v["destino"], round(v["salida_h"], 2),
                        round(v["salida_h"] + G["beta"][(v["origen"], v["destino"])], 2), round(v["carga_t"], 4),
                        v["modo"]])
    with open(d / "carga.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["origen", "destino", "dia", "ton", "tramos", "op_embarque", "cambia_operador"])
        for m in manifiesto:
            w.writerow([m["origen"], m["destino"], m["dia"], round(m["ton"], 4),
                        ">".join(f"{a}-{b}" for a, b in m["tramos"]), m["op_embarque"], int(m["cambia_operador"])])
    with open(d / "kpis.json", "w") as fh:
        json.dump(res, fh, indent=2, default=str)


# =============================================================================
# Pipeline
# =============================================================================
def crear_log(salida):
    """Función de log que imprime (sin buffer) y, si hay carpeta de salida, también escribe en salida/log.txt."""
    archivo = None
    if salida:
        Path(salida).mkdir(parents=True, exist_ok=True)
        archivo = open(Path(salida) / "log.txt", "a", encoding="utf-8")

    def log(*a):
        texto = " ".join(str(x) for x in a)
        print(texto, flush=True)
        if archivo:
            archivo.write(texto + "\n")
            archivo.flush()
    return log


def correr(datos, par, log=print, salida=None):
    """Pipeline completo: preparar datos -> armar maestro -> generar columnas -> MIP -> repartir carga ->
    verificaciones independientes -> KPI. Devuelve (resultados, maestro, carga por vuelo)."""
    t0 = time.time()
    G = preparar(datos, par)
    M = construir_maestro(datos, par, G)
    rutas_iniciales(M)                     # una ruta trivial por avión (esperar en su aeropuerto de mantenimiento)
    res = dict(parametros=asdict(par), tamano=M["tamano_base"])
    log(f"[maestro] {M['tamano_base']}  (preparar+construir: {time.time() - t0:.0f}s)")
    archivo_columnas = str(Path(salida) / "columnas.json") if salida else None
    if par.columnas_in:
        cargar_columnas(M, par.columnas_in, log)
    try:
        hist = generar_columnas(M, log, archivo_columnas)
    except KeyboardInterrupt:                    # Ctrl+C: no se pierden las rutas generadas hasta ahora
        if archivo_columnas:
            guardar_columnas(M, archivo_columnas)
            log(f"[columnas] INTERRUMPIDO con Ctrl+C: {len(M['lam'])} rutas guardadas en {archivo_columnas}. "
                f"Para continuar: agrega --columnas-in {archivo_columnas} (y --max-iter 0 para pasar directo al dive y al MIP).")
        raise
    if archivo_columnas:
        guardar_columnas(M, archivo_columnas)
        log(f"[columnas] {len(M['lam'])} rutas guardadas en {archivo_columnas}")
    res["cg"] = dict(iteraciones=len(hist), convergio=M["cg_convergio"], motivo_parada=M["cg_motivo"],
                     obj_lp=M["obj_lp"], cota_lagrangiana=M["cota_lagr"], columnas=len(M["lam"]))
    inicio = None
    if par.dive:
        inicio, res["dive"] = price_and_dive(M, log)
        if archivo_columnas:                               # el dive agrega columnas: se guardan también
            guardar_columnas(M, archivo_columnas)
    res["maestro_final"] = dict(filas=M["lp"].nf, columnas=M["lp"].nc, slots_activos=len(M["slot_filas"]),
                                bloques_through_activos=len(M["comp_info"]), de=len(G["compuestos"]))
    log(f"[maestro final] {res['maestro_final']}")
    resolver_entero(M, log, inicio)
    kpi, fallas, por_vuelo = kpis_y_chequeos(M)
    res["mip"] = dict(estado=M["estado_mip"], cota=M["cota_mip"])
    res["kpi"] = kpi
    res["chequeos_fallas"] = fallas
    res["gap_vs_cota_lp"] = (M["obj_lp"] - kpi["margen_neto_usd"]) / max(abs(M["obj_lp"]), 1.0)
    res["tiempo_s"] = time.time() - t0
    log("[KPI] " + ", ".join(f"{k}={v:,.2f}" if isinstance(v, float) else f"{k}={v}"
                             for k, v in kpi.items() if not isinstance(v, list)))
    log(f"[chequeos] {len(fallas)} fallas" + (": " + "; ".join(fallas[:5]) if fallas else ""))
    log(f"[fin] margen neto semanal = {kpi['margen_neto_usd']:,.0f} USD; brecha contra la relajación lineal = "
        f"{res['gap_vs_cota_lp']:.2%}; tiempo total {res['tiempo_s'] / 60:.1f} min")
    return res, M, por_vuelo


# =============================================================================
# Pruebas de código (NO resuelven el modelo)
# =============================================================================
def _estadistica_modos(rutas):
    cnt = Counter()
    for r in rutas:
        for v in r["vuelos"]:
            cnt[v[4]] += 1
    return dict(cnt)


def probar_codigo(datos, par, log=print):
    log("1) calibración de signo de duales en LP de juguete:")
    for s in ("highs", "gurobi"):
        try:
            log(f"   {s}: signo = {LP.calibrar(s)}")
        except Exception as e:
            log(f"   {s}: no disponible ({type(e).__name__})")
    G = preparar(datos, par)
    ns = len(G["slots"])
    log(f"   delta={par.delta} h: tramos con variante vacío (E)={len(G['EN'])}, con variante lleno (F)={len(G['FN'])}, "
        f"compuestos={len(G['compuestos'])} (puros={sum(1 for c in G['compuestos'] if c['pura'])}), arcos={len(G['AR_lab'])}")
    log("2) DP de pricing con pesos fabricados (cada vuelo vale cV + 60000): rutas deben pasar chequear_ruta")
    base = -G["S_cV"] + 60000.0
    Wt = tabla_pesos(base, np.zeros(ns), np.zeros(ns))
    mu_t = np.full(len(G["compuestos"]), 15000.0)
    arcw = pesos_de_arcos(G, par, Wt, mu_t)
    malas = 0
    for k in G["aviones"]:
        mejor, rutas = pricing_avion(G, par, k, arcw, 0.0)
        for r in rutas:
            fl = chequear_ruta(G, datos, k, r)
            malas += len(fl)
            log(f"   {k}: valor={r['valor']:.0f} vuelos={len(r['vuelos'])} cambios={len(r['cambios'])} "
                f"through={len(r['cids'])} modos={_estadistica_modos([r])} fallas={fl}")
            break
    log(f"   total fallas de chequeo: {malas}")
    log("3) DP de pricing vs LP de flujo sobre la misma red (pesos aleatorios por modo):")
    d1 = verificar_pricing(datos, par, 0, log)
    log("   (sin ventana de mantenimiento, enumerando aeropuertos de partida)")
    d2 = verificar_pricing(datos, par, 1, log, sin_mantenimiento=True)
    log(f"   diferencia máxima: {max(d1, d2):.2e}")
    log("4) forma de pesos_arcos con duales aleatorios (solo dimensiones; maestro completo, sin generación perezosa):")
    par4 = Parametros(**{**asdict(par), "perezoso": False})
    M = construir_maestro(datos, par4, G)
    rutas_iniciales(M)
    rng = np.random.default_rng(0)
    dd = rng.normal(0.0, 20000.0, M["lp"].nf)
    for fs in M["slot_filas"].values():
        for q, fila in fs.get("zF", {}).items():
            dd[fila] = rng.uniform(0.0, 5000.0)
        for q, fila in fs["zq"].items():
            dd[fila] = rng.uniform(0.0, 20000.0)
        dd[fs["mn"]] = rng.uniform(0.0, 3000.0)
        dd[fs["cap"]] = rng.uniform(0.0, 800.0)
    for k in G["aviones"]:
        dd[M["fila_av"][k]] = -1e7                 # fuerza costo reducido positivo para ejercitar la comparacion
    base, eta, theta, mu = pesos_arcos(M, dd)
    log(f"   base={base.shape} clases={list(eta)} mu={ {q: v.shape for q, v in mu.items()} }")
    log("5) costo reducido de la DP vs costo reducido calculado desde los coeficientes de la columna del maestro:")
    dif = 0.0
    arcw_q = {q: pesos_de_arcos(G, par, tabla_pesos(base, eta[q], theta[q]), mu[q]) for q in G["clases"]}
    for k in G["aviones"]:
        pi_k = dd[M["fila_av"][k]]
        mejor, rutas = pricing_avion(G, par, k, arcw_q[G["Q"][k]], pi_k)
        if not rutas:
            log(f"   {k}: sin rutas con costo reducido positivo (mejor={mejor:.1f})")
            continue
        r = rutas[0]
        rc = rc_ruta(M, k, r, dd, mu)
        dif = max(dif, abs(rc - (r["valor"] - pi_k)))
        log(f"   {k}: rc DP={r['valor'] - pi_k:,.2f}  rc por coeficientes={rc:,.2f}  activaciones through={len(r['cids'])}"
            f"  modos={_estadistica_modos([r])}")
    log(f"   diferencia máxima: {dif:.2e}")
    log("6) reglas de TAT: pesos fabricados que premian un modo; las rutas deben pasar chequear_ruta (incluye el hueco)")
    base0 = -G["S_cV"]
    for nombre, fila, bono in (("vuelos vacíos E", 1, 70000.0), ("vuelos que pueden ir llenos F", 2, 70000.0),
                               ("cadenas through puras", 3, 70000.0)):
        Wt = tabla_pesos(base0, np.zeros(ns), np.zeros(ns))
        Wt[fila, :ns] += bono
        mu6 = np.zeros(len(G["compuestos"]))
        if fila == 3:
            mu6 = np.array([60000.0 if c["pura"] else 0.0 for c in G["compuestos"]])
        arcw6 = pesos_de_arcos(G, par, Wt, mu6)
        malas6, modos, pares = 0, Counter(), Counter()
        for k in G["aviones"]:
            mejor, rutas = pricing_avion(G, par, k, arcw6, 0.0)
            if not rutas:
                continue
            r = rutas[0]
            malas6 += len(chequear_ruta(G, datos, k, r))
            modos.update(_estadistica_modos([r]))
            vs = sorted(r["vuelos"], key=lambda v: v[3])
            for a, b in zip(vs, vs[1:]):
                if a[4] == "E" and b[4] == "E":
                    pares["E->E"] += 1
                    pares["E->E con hueco < tau70"] += int(b[3] - a[3] < G["tau70"][a[1]])
                if a[4] in ("F", "PF") and b[4] in ("F", "PF"):
                    pares["F->F"] += 1
                    pares["F->F con hueco = tau90 > tau70"] += int(b[3] - a[3] >= G["tau90"][a[1]] > G["tau70"][a[1]])
        log(f"   {nombre}: fallas={malas6}  modos={dict(modos)}  pares={dict(pares)}")
        malas += malas6
    log("7) cadenas puras que existen solo por la regla de 90 min (lleno -> lleno con la MISMA carga usa 50 min):")
    solo90 = [i for i, c in enumerate(G["compuestos"])
              if c["pura"] and all(x == "PF" for x in c["tipos"])
              and any(G["f_arr"][c["legs"][j]] for j in range(len(c["legs"]) - 1))
              and not any(G["e_arr"][c["legs"][j]] for j in range(len(c["legs"]) - 1))]
    if not solo90:
        log("   no existen en esta instancia con este delta (aparecen con bloques más finos)")
    else:
        mu7 = np.zeros(len(G["compuestos"]))
        mu7[solo90] = 80000.0
        arcw7 = pesos_de_arcos(G, par, tabla_pesos(-G["S_cV"], np.zeros(ns), np.zeros(ns)), mu7)
        malas7, usadas, menor90 = 0, 0, 0
        for k in G["aviones"]:
            mejor, rutas = pricing_avion(G, par, k, arcw7, 0.0)
            if not rutas:
                continue
            r = rutas[0]
            malas7 += len(chequear_ruta(G, datos, k, r))
            for ci in r["cids"]:
                if ci in solo90:
                    c = G["compuestos"][ci]
                    usadas += 1
                    menor90 += int(all(c["offs"][j + 1] - c["offs"][j] < G["tau90"][c["legs"][j]]
                                       for j in range(len(c["legs"]) - 1)))
        log(f"   {len(solo90)} compuestos de este tipo; rutas con ellos: fallas={malas7}, activaciones={usadas}, "
            f"con hueco < tau90 (usan los 50 min)={menor90}")
        malas += malas7
    log("8) generación perezosa y estabilización vs maestro completo (el LP convergido debe ser idéntico y la cota válida):")
    sol = _solver_prueba()
    objs, cota_ok = {}, True
    for nombre, kw in (("maestro completo", dict(perezoso=False, estabilizar=False)),
                       ("perezoso", dict(perezoso=True, estabilizar=False)),
                       ("perezoso + Wentges", dict(perezoso=True, estabilizar=True))):
        p8 = Parametros(**{**asdict(par), **kw, "solver": sol, "gap_cg": 0.0, "limite_cg_s": 900.0, "max_iter": 500,
                           "dive": False})
        G8 = preparar(datos, p8)
        M8 = construir_maestro(datos, p8, G8)
        rutas_iniciales(M8)
        h8 = generar_columnas(M8, lambda *a: None)
        objs[nombre] = M8["obj_lp"]
        c_min = min(h[2] for h in h8 if h[2] is not None) - M8["obj_lp"]
        cota_ok &= c_min >= -1e-6 * max(abs(M8["obj_lp"]), 1.0)
        log(f"   {nombre:20s} LP={M8['obj_lp']:,.4f}  iteraciones={len(h8)}  filas={M8['lp'].nf}  columnas={M8['lp'].nc}  "
            f"convergió={M8['cg_convergio']}  (cota - LP) mínima={c_min:,.2e}")
    ref8 = objs["maestro completo"]
    dif8 = max(abs(v - ref8) for v in objs.values()) / max(abs(ref8), 1.0)
    log(f"   diferencia relativa máxima entre los tres LP: {dif8:.2e}; cota siempre >= LP convergido: {cota_ok}")
    if dif8 > 1e-6 or not cota_ok:
        malas += 1
    log("9) corrida completa con y sin price-and-dive (0 fallas de chequeo; el MIP con partida del dive no empeora):")
    margen = {}
    for nombre, dv in (("sin dive", False), ("con dive", True)):
        p9 = Parametros(**{**asdict(par), "solver": sol, "dive": dv, "gap_cg": 0.001, "limite_cg_s": 600.0,
                           "t_mip": 300.0, "gap_mip": 0.0001, "dive_cg_s": 120.0, "limite_dive_s": 600.0})
        res9, M9, _ = correr(datos, p9, lambda *a: None)
        margen[nombre] = res9["kpi"]["margen_neto_usd"]
        malas += len(res9["chequeos_fallas"])
        extra = f"  dive: rondas={res9['dive']['rondas']} LP con rutas fijas={res9['dive']['obj_dive_lp']:,.0f}" if dv else ""
        log(f"   {nombre}: margen={margen[nombre]:,.0f} USD  LP={res9['cg']['obj_lp']:,.0f}  fallas={len(res9['chequeos_fallas'])}{extra}")
    if margen["con dive"] < margen["sin dive"] * (1 - 1e-3) - 1.0:
        log("   AVISO: con dive el margen salió menor que sin dive (puede pasar si el MIP se corta por brecha o tiempo)")
    log("10) capa del solver (LP de juguete): fila creada después de las columnas, cambio de coeficiente, cotas, barrera:")
    for nombre_solver in ("highs", "gurobi"):
        for metodo in ("primal", "dual", "barrera"):
            try:
                lp = LP(nombre_solver, False, None, "", metodo)
            except Exception as e:
                log(f"   {nombre_solver}/{metodo}: no disponible ({type(e).__name__})")
                break
            r1, r2 = lp.nueva_fila("<", 4.0), lp.nueva_fila("<", 3.0)
            cx = lp.nueva_col(2.0, 0.0, INF, [(r1, 1.0), (r2, 1.0)])
            cy = lp.nueva_col(1.0, 0.0, INF, [(r1, 1.0)])
            lp.resolver_lp()
            o0 = lp.objetivo()                                   # x=3, y=1 -> 7
            r3 = lp.nueva_fila("<", 1.0)                         # fila nueva sin coeficiente de y
            cz = lp.nueva_col(5.0, 0.0, INF, [(r3, 1.0)])
            lp.resolver_lp()
            o1 = lp.objetivo()                                   # x=3, y=1, z=1 -> 12
            lp.cambiar_coef(r3, cy, 1.0)                         # ahora z + y <= 1
            lp.resolver_lp()
            o2 = lp.objetivo()                                   # x=3, z=1, y=0 -> 11
            lp.fijar_cotas(cz, 0.0, 0.0)
            lp.resolver_lp()
            o3 = lp.objetivo()                                   # z=0: x=3, y=1 -> 7
            lp.fijar_cotas(cz, 0.0, INF)
            lp.resolver_lp()
            o4 = lp.objetivo()                                   # de vuelta a 11
            d = lp.duales()
            esperado = (7.0, 12.0, 11.0, 7.0, 11.0)
            ok = all(abs(a - b) < 1e-6 for a, b in zip((o0, o1, o2, o3, o4), esperado)) and abs(d[r2] - 2.0) < 1e-6 \
                and abs(d[r3] - 5.0) < 1e-6 and len(lp.rhs) == lp.nf == 3
            log(f"   {nombre_solver}/{metodo}: objetivos={tuple(round(v, 6) for v in (o0, o1, o2, o3, o4))} duales(r2,r3)="
                f"({d[r2]:.4f}, {d[r3]:.4f}) -> {'OK' if ok else 'FALLA'}")
            if not ok:
                malas += 1
    return malas


def _solver_prueba():
    """Solver para los LP chicos de verificación: HiGHS si está instalado; si no, Gurobi."""
    try:
        import highspy  # noqa: F401
        return "highs"
    except ImportError:
        return "gurobi"


def verificar_pricing(datos, par, semilla=0, log=print, sin_mantenimiento=False):
    """Compara la DP de pricing con un LP de flujo de camino mínimo sobre la MISMA red desenrollada
    (pesos aleatorios, algunos negativos, distintos por modo). La DP debe dar el mismo óptimo por inicio."""
    G = preparar(datos, par)
    if sin_mantenimiento:
        G["mant"] = {}
    rng = np.random.default_rng(semilla)
    T, nO, nA = G["T"], len(OPS), len(G["A"])
    ns = len(G["slots"])
    Wt = rng.normal(5000.0, 30000.0, (4, ns + 1))
    Wt[:, ns] = 0.0
    mu = rng.uniform(0.0, 40000.0, len(G["compuestos"]))
    arcw = pesos_de_arcos(G, par, Wt, mu)
    peor = 0.0
    for k in G["aviones"]:
        hk = G["io"][G["op_av"][k]]
        con = k in G["mant"]
        if con:
            a_k, b0, b1 = G["mant"][k]
            s0, uend = b1 + 1, b0 + T
            starts = [(o, G["ia"][a_k]) for o in range(nO)]
        else:
            s0, uend = 0, T
            starts = [(hk, a) for a in range(nA)]
        mejor_dp, _ = pricing_avion(G, par, k, arcw, 0.0)
        mejor_lp = -INF
        for (o_s, a_s) in starts:
            lp = LP(_solver_prueba(), False, None)
            fila = {}

            def fi(fl, o, a, u):
                key = (fl, o, a, u)
                if key not in fila:
                    rhs = 1.0 if key == (0, o_s, a_s, s0) else 0.0
                    if (con and key == (0, o_s, a_s, uend)) or (not con and key == (0, hk, a_s, uend)):
                        rhs = -1.0
                    fila[key] = lp.nueva_fila("=", rhs)
                return fila[key]

            def arco(peso, de, a):
                lp.nueva_col(peso, 0.0, 1.0, [(fi(*de), 1.0), (fi(*a), -1.0)])
            for u in range(s0, uend):
                for fl in range(3):
                    for o in range(nO):
                        for a in range(nA):
                            if u == T - 1 and o != hk:
                                continue
                            arco(0.0, (fl, o, a, u), (fl, o, a, u + 1))
                for ai in G["por_t_ar"][u % T]:
                    dur = int(G["AR_dur"][ai])
                    arr = u + dur
                    if arr > uend or (u < T and arr >= T and G["AR_o1"][ai] != hk):
                        continue
                    for fl0 in ESTADOS_ORIGEN[int(G["AR_cls"][ai])]:
                        arco(arcw[ai], (fl0, int(G["AR_o0"][ai]), int(G["AR_a0"][ai]), u),
                             (int(G["AR_fl"][ai]), int(G["AR_o1"][ai]), int(G["AR_a1"][ai]), arr))
            for u in range(s0, uend + 1):
                if (not con) and u == uend:
                    continue
                for fl in range(3):
                    for p in range(nO):
                        for o in range(nO):
                            for a in range(nA):
                                if G["SW"][p, o, a]:
                                    arco(-par.kappa, (fl, o, a, u), (fl, p, a, u))
            lp.resolver_lp()
            mejor_lp = max(mejor_lp, lp.objetivo())
        dif = abs(mejor_dp - mejor_lp)
        peor = max(peor, dif)
        log(f"   {k}: DP={mejor_dp:,.2f}  LP flujo={mejor_lp:,.2f}  dif={dif:.2e}")
    return peor


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--instancia", choices=["mini", "mini3", "completa"], default="mini",
                    help="completa = los 44 aeropuertos y 19 aviones; mini/mini3 = instancias de prueba del código")
    ap.add_argument("--datos", default="data", help="carpeta con los CSV originales (por ejemplo 'data/raw data')")
    ap.add_argument("--solo-construir", action="store_true", help="arma el maestro, muestra su tamaño y termina")
    ap.add_argument("--probar-codigo", action="store_true", help="pruebas del código (no resuelven el modelo)")
    ap.add_argument("--salida", default="resultados_cg", help="carpeta de resultados")
    ap.add_argument("--msg", action="store_true", help="log interno del solver en cada LP")
    for campo, default in asdict(Parametros()).items():
        if campo == "msg":
            continue
        nom = "--" + campo.replace("_", "-")
        if isinstance(default, bool):
            ap.add_argument(nom, type=lambda s: s.lower() in ("1", "true", "si", "sí"), default=default)
        else:
            tipo = int if campo == "hilos" else (type(default) if default is not None else float)
            ap.add_argument(nom, type=tipo, default=default)
    a = ap.parse_args()
    par = Parametros(**{k: getattr(a, k) for k in asdict(Parametros()) if k != "msg"}, msg=a.msg)
    if par.solver == "gurobi":
        try:
            import gurobipy  # noqa: F401
        except ImportError:
            print("AVISO: gurobipy no está instalado; se usa HiGHS (solo sirve para instancias chicas).", flush=True)
            par.solver = "highs"
    datos = cargar(a.datos)
    if a.instancia == "mini":
        datos = recortar(datos, aeropuertos=MINI_AEROPUERTOS, aviones=MINI_AVIONES)
    elif a.instancia == "mini3":
        datos = recortar(datos, aeropuertos=MINI3_AEROPUERTOS, aviones=MINI3_AVIONES)
    if a.probar_codigo:
        malas = probar_codigo(datos, par)
        print(f"RESULTADO DE LAS PRUEBAS: {'OK, 0 fallas de chequeo' if malas == 0 else str(malas) + ' fallas'}", flush=True)
        return
    if a.solo_construir:
        t = time.time()
        G = preparar(datos, par)
        M = construir_maestro(datos, par, G)
        rutas_iniciales(M)
        print("maestro:", M["tamano_base"], f"slots de vuelo={len(G['slots'])}", f"({time.time() - t:.1f}s)")
        return
    log = crear_log(a.salida)
    log(f"[inicio] instancia={a.instancia} datos={a.datos} solver={par.solver} delta={par.delta} "
        f"cadena_max={par.cadena_max} salida={a.salida}")
    try:
        res, M, por_vuelo = correr(datos, par, log, a.salida)
    except Exception:
        log(traceback.format_exc())
        log("[error] la corrida falló. Si ya existe columnas.json, puedes reanudar con --columnas-in (ver guía).")
        sys.exit(1)
    exportar(res, M, por_vuelo, a.salida)
    log(f"[salida] itinerario.csv, carga.csv, kpis.json, columnas.json y log.txt en {a.salida}")


if __name__ == "__main__":
    main()