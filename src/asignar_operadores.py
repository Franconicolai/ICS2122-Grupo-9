"""
Interchange: elige la filial que opera cada vuelo, con los vuelos y la carga fijos.

Un interchange es el punto donde un avión pasa a ser operado por otra filial a mitad de rotación; es posible
entre dos operadores solo si ambos están habilitados en el aeropuerto (interchange_airports.csv). Cada vuelo usa
los derechos de tráfico, el costo ex-fuel por hora y el handling de la filial que lo opera. Como la operación es
cíclica, el avión vuelve a su operador base en el borde de la semana. Por defecto (borde_base=False) basta volver
en tierra, en el aeropuerto del borde, si allí están habilitadas ambas filiales; con borde_base=True el primer y
el último vuelo los opera el operador base.

Para cada avión es un camino más corto en un grafo de capas (un nodo por vuelo y filial, 4 filiales), así que la
programación dinámica entrega el óptimo exacto para esos vuelos y esa carga. Supuestos: el interchange no tiene
costo ni tiempo en tierra adicional, y un transbordo exige que las filiales que operan el vuelo que entrega y el
que recibe estén habilitadas en el aeropuerto (la misma regla de soporte del validador).
"""
import math
import os
from collections import defaultdict

import pandas as pd

RAW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'raw data')
INF = float('inf')


def cargar_datos_operadores(ruta_raw=RAW):
    rd = lambda f: pd.read_csv(os.path.join(ruta_raw, f))
    cp = rd('cost_params.csv')
    inter = rd('interchange_airports.csv')
    ops = sorted(c for c in inter.columns if c != 'airport')
    return {
        'ops': ops,
        'base': dict(zip(rd('fleet.csv').aircraft_id, rd('fleet.csv').operator)),
        'exf': {r.operator: float(r.value) for r in cp.itertuples() if r.param == 'ex_fuel_usd_per_block_hour'},
        'hdl': {r.operator: float(r.value) for r in cp.itertuples() if r.param == 'handling_usd_per_ton'},
        'pais': dict(zip(rd('airports.csv').iata, rd('airports.csv').country)),
        'derechos': {(r.operator, r.country) for r in rd('traffic_rights.csv').itertuples() if r.allowed == 1},
        'soporte': {(r.airport, o) for r in inter.itertuples() for o in ops if getattr(r, o) == 1},
    }


def _podar_estados(estados):
    """Elimina estados dominados: a igual filial y cambios, más horas base y menor costo siempre es mejor."""
    grupos = defaultdict(list)
    for (op, cambios, segundos_base), valor in estados.items():
        grupos[op, cambios].append((segundos_base, valor))
    podados = {}
    for (op, cambios), opciones in grupos.items():
        mejor_costo = INF
        for segundos_base, valor in sorted(opciones, key=lambda opcion: opcion[0], reverse=True):
            costo = valor[0]
            if costo < mejor_costo - 1e-8:
                podados[op, cambios, segundos_base] = valor
                mejor_costo = costo
    return podados


def asignar_operadores(solucion, datos=None, borde_base=False, max_interchanges=None, min_share_base=0.0):
    """Devuelve (itinerario con ``op`` en cada vuelo, resumen).

    ``max_interchanges`` limita globalmente los cambios de filial de toda la flota. ``min_share_base`` exige, para
    cada avión utilizado, que al menos esa fracción de sus horas bloque sea operada por su filial oficial. El
    problema sigue resolviéndose exactamente: primero se obtiene la frontera costo/cambios/horas-base de cada avión
    mediante programación dinámica y luego se combinan esas fronteras con una mochila de cambios global.
    """
    if max_interchanges is not None:
        if int(max_interchanges) != max_interchanges or max_interchanges < 0:
            raise ValueError('max_interchanges debe ser un entero no negativo o None')
        max_interchanges = int(max_interchanges)
    if not 0.0 <= min_share_base <= 1.0:
        raise ValueError('min_share_base debe estar entre 0 y 1')
    D = datos or cargar_datos_operadores()
    ops, base, sop = D['ops'], D['base'], D['soporte']
    # toneladas que paga cada vuelo en handling (embarque inicial y transbordos recibidos)
    ton = defaultdict(float)
    for c in solucion['cargas']:
        ton[c['k'], c['s']] += c['b']
    # filiales admitidas en cada vuelo por los transbordos que entrega o recibe
    admitidas = {}
    for tr in solucion.get('transferencias', []):
        ton[tr['to_k'], int(tr['to_s'])] += float(tr['tons'])
        for clave in ((tr['from_k'], int(tr['from_s'])), (tr['to_k'], int(tr['to_s']))):
            admitidas[clave] = admitidas.get(clave, set(ops)) & {o for o in ops if (tr['airport'], o) in sop}

    def costo(k, l, o):
        oo, dd = l['tramo']
        if (o, D['pais'][oo]) not in D['derechos'] or (o, D['pais'][dd]) not in D['derechos']:
            return INF
        if o not in admitidas.get((k, l['pos']), ops):
            return INF
        return D['exf'][o] * (l['t_arr'] - l['t_dep']) + D['hdl'][o] * ton[k, l['pos']]

    def cambia(a, de, o):
        return de == o or ((a, de) in sop and (a, o) in sop)

    opciones_por_avion, legs_por_avion, actual_por_avion = {}, {}, {}
    for k, legs in solucion['itinerario'].items():
        legs = sorted(legs, key=lambda l: l['pos'])
        legs_por_avion[k] = legs
        if not legs:
            opciones_por_avion[k] = {0: {'costo': 0.0, 'seq': (), 'cambios': 0,
                                         'segundos_base': 0, 'segundos_total': 0}}
            actual_por_avion[k] = 0.0
            continue
        b, a0 = base[k], legs[0]['tramo'][0]
        borde_ok = (lambda o: o == b) if borde_base else (lambda o: cambia(a0, b, o))
        duraciones = [max(0, round((l['t_arr'] - l['t_dep']) * 3600)) for l in legs]
        total_segundos = sum(duraciones)
        objetivo_base = int(math.ceil(min_share_base * total_segundos - 1e-8))
        limite_k = min(max_interchanges if max_interchanges is not None else len(legs) + 1, len(legs) + 1)

        # Estado: (última filial, cambios acumulados, segundos con filial base) -> (costo, secuencia).
        # En borde flexible se cuenta también el cambio base->primera filial y al final se agrega filial->base.
        estados = {}
        for o in ops:
            c_o = costo(k, legs[0], o)
            cambios = int(not borde_base and o != b)
            if borde_ok(o) and c_o < INF and cambios <= limite_k:
                segundos_base = duraciones[0] if o == b else 0
                estados[o, cambios, segundos_base] = (c_o, (o,))
        for i in range(1, len(legs)):
            a = legs[i]['tramo'][0]
            nuevos = {}
            restantes = sum(duraciones[i + 1:])
            for (previo, cambios, segundos_base), (costo_previo, seq) in estados.items():
                for o in ops:
                    if not cambia(a, previo, o):
                        continue
                    c_o = costo(k, legs[i], o)
                    nuevos_cambios = cambios + int(previo != o)
                    if c_o >= INF or nuevos_cambios > limite_k:
                        continue
                    nuevos_segundos = segundos_base + (duraciones[i] if o == b else 0)
                    if nuevos_segundos + restantes < objetivo_base:
                        continue
                    clave = (o, nuevos_cambios, nuevos_segundos)
                    candidato = (costo_previo + c_o, seq + (o,))
                    if clave not in nuevos or candidato[0] < nuevos[clave][0] - 1e-8:
                        nuevos[clave] = candidato
            estados = _podar_estados(nuevos)
            if not estados:
                break

        opciones = {}
        for (o, cambios, segundos_base), (costo_total, seq) in estados.items():
            if not borde_ok(o) or segundos_base < objetivo_base:
                continue
            cambios_total = cambios + int(not borde_base and o != b)
            if cambios_total > limite_k:
                continue
            opcion = {'costo': costo_total, 'seq': seq, 'cambios': cambios_total, 'segundos_base': segundos_base,
                      'segundos_total': total_segundos}
            anterior = opciones.get(cambios_total)
            if (anterior is None or costo_total < anterior['costo'] - 1e-8
                    or (abs(costo_total - anterior['costo']) <= 1e-8
                        and segundos_base > anterior['segundos_base'])):
                opciones[cambios_total] = opcion
        if not opciones:
            regla = f', mínimo {100 * min_share_base:g}% con {b}' if min_share_base else ''
            raise ValueError(f'{k}: no hay asignación de filiales factible{regla}')
        opciones_por_avion[k] = opciones
        actual_por_avion[k] = sum(costo(k, l, l.get('op') or b) for l in legs)

    # Una opción por avión y, si corresponde, presupuesto global de interchanges.
    seleccion = {}
    if max_interchanges is None:
        for k, opciones in opciones_por_avion.items():
            seleccion[k] = min(opciones.values(), key=lambda x: (x['costo'], x['cambios'], -x['segundos_base']))
    else:
        dp = {0: (0.0, {})}
        for k, opciones in opciones_por_avion.items():
            nuevos = {}
            for usados, (costo_acum, elegidas) in dp.items():
                for cambios, opcion in opciones.items():
                    total = usados + cambios
                    if total > max_interchanges:
                        continue
                    candidato = costo_acum + opcion['costo']
                    if total not in nuevos or candidato < nuevos[total][0] - 1e-8:
                        nuevos[total] = (candidato, {**elegidas, k: opcion})
            dp = nuevos
            if not dp:
                break
        if not dp:
            raise ValueError(f'no hay asignación de filiales con máximo {max_interchanges} interchanges')
        mejor_total = min(dp, key=lambda c: (dp[c][0], c))
        seleccion = dp[mejor_total][1]

    itinerario = {}
    resumen = {'ahorro_usd': 0.0, 'interchanges': 0, 'vuelos_otra_filial': 0, 'horas_base': 0.0,
               'horas_totales': 0.0, 'max_interchanges': max_interchanges,
               'min_share_base': min_share_base, 'por_avion': {}}
    for k, legs in legs_por_avion.items():
        opcion = seleccion[k]
        seq = opcion['seq']
        b = base[k]
        cambios = opcion['cambios']
        itinerario[k] = [{**{c: v for c, v in l.items() if c != 'op'}, **({'op': o_} if o_ != b else {})}
                         for l, o_ in zip(legs, seq)]
        resumen['ahorro_usd'] += actual_por_avion[k] - opcion['costo']
        resumen['interchanges'] += cambios
        resumen['vuelos_otra_filial'] += sum(o_ != b for o_ in seq)
        resumen['horas_base'] += opcion['segundos_base'] / 3600
        resumen['horas_totales'] += opcion['segundos_total'] / 3600
        share = (opcion['segundos_base'] / opcion['segundos_total'] if opcion['segundos_total'] else 1.0)
        resumen['por_avion'][k] = {'base': b, 'ahorro_usd': round(actual_por_avion[k] - opcion['costo'], 2),
                                   'interchanges': cambios, 'share_base': share,
                                   'filiales': ''.join(o_[0] for o_ in seq)}
    resumen['share_base'] = (resumen['horas_base'] / resumen['horas_totales']
                             if resumen['horas_totales'] else 1.0)
    return itinerario, resumen
