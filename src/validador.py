"""
Módulo: validador.py
Descripción: verificador INDEPENDIENTE de itinerarios. Lee directamente los CSV/YAML originales
(no usa estructuras_datos.py ni gurobi_model.py) y comprueba, regla por regla, que la solución sea
ejecutable, recalculando además el margen neto desde cero. Sirve para detectar errores de modelación:
si el modelo dice que una solución es óptima pero el validador encuentra violaciones (o un objetivo
distinto), hay un error en el modelo.
"""

import heapq
import math
import os
from datetime import datetime
from typing import Dict, Any, List, Optional

import pandas as pd
import yaml

TOL = 1e-4
UMBRAL_LLENO = 0.95  # supuesto: "lleno" = carga >= 95 % del payload (ver README); 0.005 t de holgura numérica


def _cargar_raw(ruta_raw: str) -> Dict[str, Any]:
    """Función _cargar_raw: [Descripción pendiente]."""
    rd = lambda f: pd.read_csv(os.path.join(ruta_raw, f))
    with open(os.path.join(ruta_raw, 'ops_rules.yaml'), encoding='utf-8') as f:
        reglas = yaml.safe_load(f)
    cp = {(r.param, r.operator): float(r.value) for r in rd('cost_params.csv').itertuples()}
    fleet = rd('fleet.csv')
    ap = rd('airports.csv')
    inicio = datetime.fromisoformat(str(reglas['week_start']))
    mant = {}
    for r in rd('maintenance.csv').itertuples():
        mant[r.aircraft_id] = (r.airport,
                               (datetime.fromisoformat(r.start_datetime) - inicio).total_seconds() / 3600.0,
                               (datetime.fromisoformat(r.end_datetime) - inicio).total_seconds() / 3600.0)
    dw = rd('demand_weekly.csv')
    legs = rd('legs_catalog.csv')
    intercambio = rd('interchange_airports.csv')
    return {
        'reglas': reglas,
        'op': dict(zip(fleet.aircraft_id, fleet.operator)),
        'payload': dict(zip(fleet.aircraft_id, fleet.payload_tons.astype(float))),
        'pais': dict(zip(ap.iata, ap.country)),
        'block': {(r.origin, r.dest): float(r.block_hours) for r in legs.itertuples()},
        'distancia': {(r.origin, r.dest): float(r.distance_km) for r in legs.itertuples()},
        'permitido': {(r.operator, r.country) for r in rd('traffic_rights.csv').itertuples() if r.allowed == 1},
        'cp': cp,
        'fee': dict(zip(rd('landing_fees.csv').airport, rd('landing_fees.csv').fee_usd.astype(float))),
        'mant': mant,
        'tarifa': {(r.origin, r.dest): float(r.tariff_usd_per_kg) for r in dw.itertuples()},
        'freq': {(r.origin, r.dest): int(r.min_weekly_freq) for r in dw.itertuples() if r.min_weekly_freq > 0},
        'demanda_diaria': {(r.origin, r.dest, d): float(getattr(r, c))
                           for r in rd('demand_daily.csv').itertuples()
                           for d, c in enumerate(['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'], start=1)},
        'soporte': {(r.airport, operador): bool(getattr(r, operador))
                    for r in intercambio.itertuples()
                    for operador in intercambio.columns if operador != 'airport'},
        'inicio': inicio,
    }


def _distancia_referencia(origen: str, destino: str,
                          distancias: Dict) -> Optional[float]:
    """Distancia directa o, si no existe, camino más corto en el catálogo."""
    if (origen, destino) in distancias:
        return distancias[(origen, destino)]
    ady = {}
    for (o, d), km in distancias.items():
        ady.setdefault(o, []).append((d, km))
    mejor = {origen: 0.0}
    cola = [(0.0, origen)]
    while cola:
        km, nodo = heapq.heappop(cola)
        if nodo == destino:
            return km
        if km > mejor.get(nodo, float('inf')):
            continue
        for siguiente, arco_km in ady.get(nodo, []):
            candidato = km + arco_km
            if candidato < mejor.get(siguiente, float('inf')):
                mejor[siguiente] = candidato
                heapq.heappush(cola, (candidato, siguiente))
    return None


def validar(solucion: Dict[str, Any], config: Optional[Dict[str, Any]] = None,
            ruta_raw: Optional[str] = None, aviones: Optional[List[str]] = None,
            freq_exigibles: Optional[Dict] = None) -> Dict[str, Any]:
    """
    Parámetros
    ----------
    solucion : salida de solver_bridge.extraer_solucion.
    config   : mismas banderas del modelo (para saber qué reglas exigir).
    aviones  : aviones considerados en la instancia (los no incluidos se ignoran).
    freq_exigibles : {(o,d): f} frecuencias exigidas en la instancia (por defecto todas las de la base).
    """
    cfg = {'ciclico': True, 'tat_variable': True, 'min_ton_escala': True, 'mantenimiento': True, 'frecuencias': True,
           'demanda_diaria': False, 'dist_frecuencias': False, 'transferencias': True,
           'interchanges': True, 'borde_operador_base': False,
           'max_interchanges': None, 'min_share_base': 0.0}
    cfg.update(config or {})
    ruta_raw = ruta_raw or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'raw data')
    R = _cargar_raw(ruta_raw)
    reg = R['reglas']
    H = 168.0
    tat = {k: v / 60.0 for k, v in reg['tat_minutes'].items()}
    tecnicos = set(reg['technical_stop_airports'])
    max_bloque = float(reg['max_continuous_block_hours'])
    min_ton = float(reg['min_tons_per_extra_stop'])
    quema, precio = R['cp'][('fuel_burn_gal_per_hour', 'ALL')], R['cp'][('fuel_price_usd_per_gal', 'ALL')]

    viol: List[str] = []
    it = solucion['itinerario']
    aviones = aviones if aviones is not None else list(R['op'])
    # Interchange: cada vuelo puede indicar en 'op' la filial que lo opera; sin 'op', lo opera el operador base.
    filiales = set(R['op'].values())
    op_vuelo = lambda k, l: l['op'] if l.get('op') in filiales else R['op'][k]

    # carga por (k, s) y por commodity
    carga = {}
    for c in solucion['cargas']:
        q = tuple(c['q'])
        c = dict(c, q=q)
        carga[(c['k'], c['s'], q)] = c
    carga_vuelo = {}
    for (k, s, q), c in carga.items():
        carga_vuelo[(k, s)] = carga_vuelo.get((k, s), 0.0) + c['x']

    # Índice de vuelos para validar conexiones entre aeronaves.
    vuelo_pos = {(k, l['pos']): l for k, legs in it.items() for l in legs}
    transfer_in = {}
    transfer_out = {}
    transferencias = solucion.get('transferencias', [])
    ttr_h = solucion.get('ttr_h', cfg.get('ttr_h'))
    for tr in transferencias:
        q = tuple(tr['q'])
        toneladas = float(tr['tons'])
        origen = (tr['from_k'], int(tr['from_s']))
        receptor = (tr['to_k'], int(tr['to_s']))
        clave_salida = (origen[0], origen[1], q)
        clave_entrada = (receptor[0], receptor[1], q)
        if toneladas <= TOL:
            viol.append(f"transferencia {origen}->{receptor} de {q}: toneladas no positivas")
            continue
        if not cfg['transferencias']:
            viol.append(f"transferencia {origen}->{receptor} de {q}: transferencias desactivadas")
        if origen[0] == receptor[0]:
            viol.append(f"transferencia {origen}->{receptor} de {q}: no cambia de avión")
        if origen not in vuelo_pos or receptor not in vuelo_pos:
            viol.append(f"transferencia {origen}->{receptor} de {q}: vuelo inexistente")
            continue
        llega, sale = vuelo_pos[origen], vuelo_pos[receptor]
        aeropuerto = llega['tramo'][1]
        if aeropuerto != sale['tramo'][0] or tr.get('airport', aeropuerto) != aeropuerto:
            viol.append(f"transferencia {origen}->{receptor} de {q}: aeropuertos no coinciden")
        if aeropuerto in tecnicos:
            viol.append(f"transferencia {origen}->{receptor} de {q}: aeropuerto técnico {aeropuerto}")
        op_origen, op_receptor = op_vuelo(origen[0], llega), op_vuelo(receptor[0], sale)
        if not R['soporte'].get((aeropuerto, op_origen), False):
            viol.append(f"transferencia {origen}->{receptor} de {q}: {op_origen} sin soporte en {aeropuerto}")
        if not R['soporte'].get((aeropuerto, op_receptor), False):
            viol.append(f"transferencia {origen}->{receptor} de {q}: {op_receptor} sin soporte en {aeropuerto}")
        if ttr_h is None:
            viol.append(f"transferencia {origen}->{receptor} de {q}: falta definir Ttr")
        elif sale['t_dep'] < llega['t_arr'] + float(ttr_h) - TOL:
            viol.append(f"transferencia {origen}->{receptor} de {q}: no cumple Ttr={float(ttr_h):.2f} h")
        transfer_out[clave_salida] = transfer_out.get(clave_salida, 0.0) + toneladas
        transfer_in[clave_entrada] = transfer_in.get(clave_entrada, 0.0) + toneladas

    costo_vuelos = 0.0
    freq_real = {}
    n_interchanges = 0
    horas_base_por_avion = {}
    horas_totales_por_avion = {}
    for k in aviones:
        legs = it.get(k, [])
        if not legs:
            # avión ocioso: solo se exige mantenimiento si la config lo pide (ocioso cumple trivialmente)
            continue
        if [l['pos'] for l in legs] != list(range(1, len(legs) + 1)):
            viol.append(f"{k}: posiciones no consecutivas {[l['pos'] for l in legs]}")
        # interchanges: el cambio de filial entre dos vuelos seguidos exige que ambas estén habilitadas en el
        # aeropuerto; la rotación parte y termina con el operador base (borde_operador_base) o cambia en el borde
        base = R['op'][k]
        ops_k = [op_vuelo(k, l) for l in legs]
        for l in legs:
            if l.get('op') and l['op'] not in filiales:
                viol.append(f"{k}: operador desconocido {l['op']} en pos {l['pos']}")
        if any(op != base for op in ops_k) and not cfg['interchanges']:
            viol.append(f"{k}: vuelos operados por otra filial con interchanges desactivados")
        cambios = [(legs[i]['tramo'][1], ops_k[i], ops_k[i + 1]) for i in range(len(legs) - 1)
                   if ops_k[i] != ops_k[i + 1]]
        if cfg['ciclico']:
            if cfg['borde_operador_base']:
                for op, cual in ((ops_k[0], 'primer'), (ops_k[-1], 'último')):
                    if op != base:
                        viol.append(f"{k}: el {cual} vuelo lo opera {op}, no el operador base {base}")
            else:
                cambios += [(legs[0]['tramo'][0], base, op) for op in (ops_k[0], ops_k[-1]) if op != base]
        for aeropuerto, de, a in cambios:
            for op in (de, a):
                if not R['soporte'].get((aeropuerto, op), False):
                    viol.append(f"{k}: interchange {de}->{a} en {aeropuerto} sin habilitación de {op}")
        n_interchanges += len(cambios)
        horas_k = sum(max(0.0, float(l['t_arr']) - float(l['t_dep'])) for l in legs)
        horas_base_k = sum(max(0.0, float(l['t_arr']) - float(l['t_dep']))
                           for l, op in zip(legs, ops_k) if op == base)
        horas_totales_por_avion[k] = horas_k
        horas_base_por_avion[k] = horas_base_k
        share_base_k = horas_base_k / horas_k if horas_k else 1.0
        if share_base_k + TOL < float(cfg.get('min_share_base') or 0.0):
            viol.append(f"{k}: opera {100 * share_base_k:.2f}% de sus horas con {base}; "
                        f"mínimo {100 * float(cfg['min_share_base']):.2f}%")
        for l, op in zip(legs, ops_k):
            o, d = l['tramo']
            if (o, d) not in R['block']:
                viol.append(f"{k}: tramo {o}-{d} no está en el catálogo")
                continue
            if R['block'][(o, d)] > max_bloque + TOL:
                viol.append(f"{k}: tramo {o}-{d} dura {R['block'][(o, d)]} h > {max_bloque} h")
            if (op, R['pais'][o]) not in R['permitido'] or (op, R['pais'][d]) not in R['permitido']:
                viol.append(f"{k}: operador {op} sin derechos de tráfico en {o}-{d}")
            if abs(l['t_arr'] - l['t_dep'] - R['block'][(o, d)]) > TOL:
                viol.append(f"{k}: llegada != salida + duración en {o}-{d} (pos {l['pos']})")
            if l['t_dep'] < -TOL or l['t_arr'] > H + TOL:
                viol.append(f"{k}: vuelo fuera de la semana ({l['t_dep']:.2f}-{l['t_arr']:.2f})")
            freq_real[(o, d)] = freq_real.get((o, d), 0) + 1
            costo_vuelos += (quema * precio + R['cp'][('ex_fuel_usd_per_block_hour', op)]) * R['block'][(o, d)] + R['fee'][d]
            # capacidad y mínimo por vuelo
            load = carga_vuelo.get((k, l['pos']), 0.0)
            if load > R['payload'][k] + TOL:
                viol.append(f"{k}: carga {load:.2f} t > payload {R['payload'][k]} t en pos {l['pos']}")
            if cfg['min_ton_escala'] and TOL < load < min_ton - TOL:
                viol.append(f"{k}: vuelo pos {l['pos']} lleva {load:.2f} t (0 o >= {min_ton})")
        # continuidad, TAT y cierre
        for i in range(len(legs) - 1):
            a_, b_ = legs[i], legs[i + 1]
            if a_['tramo'][1] != b_['tramo'][0]:
                viol.append(f"{k}: discontinuidad {a_['tramo']} -> {b_['tramo']}")
            gap = b_['t_dep'] - a_['t_arr']
            if cfg['tat_variable']:
                lleno = lambda s_: carga_vuelo.get((k, s_), 0.0) >= UMBRAL_LLENO * R['payload'][k] - 0.005
                if a_['tramo'][1] in tecnicos:
                    req = tat['technical_stop']
                elif lleno(a_['pos']) and lleno(b_['pos']):
                    req = tat['full_in_full_out']
                else:
                    req = tat['default']
            else:
                req = tat['default']
            if gap < req - TOL:
                viol.append(f"{k}: TAT {gap:.3f} h < {req:.3f} h entre pos {a_['pos']} y {b_['pos']}")
        if cfg['ciclico']:
            if legs[-1]['tramo'][1] != legs[0]['tramo'][0]:
                viol.append(f"{k}: rotación no cierra ({legs[0]['tramo'][0]} ... {legs[-1]['tramo'][1]})")
            if cfg['tat_variable']:
                lleno = lambda s_: carga_vuelo.get((k, s_), 0.0) >= UMBRAL_LLENO * R['payload'][k] - 0.005
                if legs[-1]['tramo'][1] in tecnicos:
                    req_cierre = tat['technical_stop']
                elif lleno(legs[-1]['pos']) and lleno(legs[0]['pos']):
                    req_cierre = tat['full_in_full_out']
                else:
                    req_cierre = tat['default']
            else:
                req_cierre = tat['default']
            if legs[0]['t_dep'] + H - legs[-1]['t_arr'] < req_cierre - TOL:
                viol.append(f"{k}: cierre temporal sin TAT suficiente ({req_cierre:.3f} h)")
        # mantenimiento
        if cfg['mantenimiento']:
            ap, ini, fin = R['mant'][k]
            ok = (legs[0]['tramo'][0] == ap and legs[0]['t_dep'] >= fin - TOL)
            for i, l in enumerate(legs):
                if l['tramo'][1] == ap and l['t_arr'] <= ini + TOL:
                    if i == len(legs) - 1 or legs[i + 1]['t_dep'] >= fin - TOL:
                        ok = True
            if not ok:
                viol.append(f"{k}: sin ventana de mantenimiento válida en {ap} [{ini:.1f}, {fin:.1f}]")

    # cargas: conservación y reglas por commodity
    por_avion_q = {}
    for (k, s, q), c in carga.items():
        por_avion_q.setdefault((k, q), {})[s] = c
    entregado = {}
    ingresos = 0.0
    handling = 0.0
    for (k, q), d in por_avion_q.items():
        legs = {l['pos']: l['tramo'] for l in it.get(k, [])}
        for s, c in sorted(d.items()):
            if s not in legs:
                viol.append(f"{k}: carga {q} en pos {s} sin vuelo")
                continue
            o, de = legs[s]
            prev = d.get(s - 1)
            entra = c['b'] + (prev['w'] if prev else 0.0) + transfer_in.get((k, s, q), 0.0)
            if abs(c['x'] - entra) > 1e-5:
                viol.append(f"{k}: balance de entrada roto {q} pos {s}")
            sale_transferido = transfer_out.get((k, s, q), 0.0)
            if abs(c['x'] - c['a'] - c['w'] - sale_transferido) > 1e-5:
                viol.append(f"{k}: balance de salida roto {q} pos {s}")
            if c['b'] > 1e-6 and o != q[0]:
                viol.append(f"{k}: embarca {q} en {o} (origen {q[0]})")
            if c['a'] > 1e-6 and de != q[1]:
                viol.append(f"{k}: descarga {q} en {de} (destino {q[1]})")
            if cfg['demanda_diaria'] and c['b'] > 1e-6:
                t0 = next(l['t_dep'] for l in it[k] if l['pos'] == s)
                dia = int(t0 // 24) + 1
                if dia != q[2]:
                    viol.append(f"{k}: embarca {q} el día {dia} (demanda del día {q[2]})")
            if c['b'] > 1e-6 and o in tecnicos:
                viol.append(f"{k}: carga en escala técnica {o}")
            if c['a'] > 1e-6 and de in tecnicos:
                viol.append(f"{k}: descarga en escala técnica {de}")
            if c['w'] > 1e-6:
                siguiente = d.get(s + 1)
                if siguiente is None or s + 1 not in legs:
                    viol.append(f"{k}: carga through {q} sale de pos {s} sin vuelo consecutivo")
                elif de != legs[s + 1][0]:
                    viol.append(f"{k}: carga through {q} no continúa en el mismo aeropuerto desde pos {s}")
            entregado[q] = entregado.get(q, 0.0) + c['a']
            handling += R['cp'][('handling_usd_per_ton', op_vuelo(k, vuelo_pos[(k, s)]))] * c['b']
    # Cada transbordo paga handling al operador que recibe la carga (el que opera el vuelo receptor).
    for tr in transferencias:
        receptor = vuelo_pos.get((tr['to_k'], int(tr['to_s'])), {})
        handling += (R['cp'][('handling_usd_per_ton', op_vuelo(tr['to_k'], receptor))]
                     * float(tr['tons']))
    for q, ton in entregado.items():
        if ton > R['demanda_diaria'][q] + 1e-5:
            viol.append(f"commodity {q}: entregado {ton:.2f} > demanda {R['demanda_diaria'][q]}")
        ingresos += 1000.0 * R['tarifa'][(q[0], q[1])] * ton
    # embarcado == entregado por commodity
    embarcado = {}
    for (k, s, q), c in carga.items():
        embarcado[q] = embarcado.get(q, 0.0) + c['b']
    for q in set(embarcado) | set(entregado):
        if abs(embarcado.get(q, 0) - entregado.get(q, 0)) > 1e-5:
            viol.append(f"commodity {q}: embarcado {embarcado.get(q, 0):.3f} != entregado {entregado.get(q, 0):.3f}")

    # frecuencias mínimas
    if cfg['frecuencias']:
        exig = freq_exigibles if freq_exigibles is not None else R['freq']
        for od, f in exig.items():
            if freq_real.get(od, 0) < f:
                viol.append(f"frecuencia {od}: {freq_real.get(od, 0)} < {f}")

    # distribución equilibrada: a lo más ceil(f/7) salidas por día UTC de cada OD comprometido
    if cfg['dist_frecuencias']:
        exig = freq_exigibles if freq_exigibles is not None else R['freq']
        por_dia = {}
        for k in aviones:
            for l in it.get(k, []):
                por_dia[(l['tramo'], int(l['t_dep'] // 24) + 1)] = por_dia.get((l['tramo'], int(l['t_dep'] // 24) + 1), 0) + 1
        for (od, dia), n in por_dia.items():
            if od in exig and n > -(-exig[od] // 7):
                viol.append(f"distribución: {od} tiene {n} salidas el día {dia} (tope {-(-exig[od] // 7)})")

    if cfg.get('max_interchanges') is not None and n_interchanges > int(cfg['max_interchanges']):
        viol.append(f"interchanges: {n_interchanges} > máximo {int(cfg['max_interchanges'])}")

    # KPI económicos y operacionales, calculados desde la misma solución que se valida.
    # CTK/ACTK es el factor de ocupación estándar; el promedio simple por tramo queda
    # separado para evitar confundir toneladas entregadas con carga efectivamente volada.
    exig = freq_exigibles if freq_exigibles is not None else R['freq']
    toneladas = sum(entregado.values())
    demanda_total = sum(R['demanda_diaria'].values())
    vuelos = sum(len(v) for v in it.values())
    horas_bloque = sum(float(l['t_arr']) - float(l['t_dep'])
                        for legs in it.values() for l in legs)
    aviones_usados = sum(bool(legs) for legs in it.values())
    costo_total = costo_vuelos + handling
    vuelos_por_operador = {o: 0 for o in sorted(filiales)}
    horas_por_operador = {o: 0.0 for o in sorted(filiales)}
    for k in aviones:
        for l in it.get(k, []):
            op = op_vuelo(k, l)
            vuelos_por_operador[op] += 1
            horas_por_operador[op] += max(0.0, float(l['t_arr']) - float(l['t_dep']))
    horas_operador_base = sum(horas_base_por_avion.values())
    pct_base_por_avion = {k: 100.0 * horas_base_por_avion[k] / horas_totales_por_avion[k]
                          for k in horas_totales_por_avion if horas_totales_por_avion[k] > TOL}

    carga_total_tramos = 0.0
    capacidad_total_tramos = 0.0
    ctk = 0.0
    actk = 0.0
    vuelos_vacios = 0
    recorrido_tkm_por_q = {}
    for k, legs in it.items():
        for l in legs:
            clave_vuelo = (k, l['pos'])
            od = tuple(l['tramo'])
            distancia = R['distancia'].get(od, 0.0)
            carga_tramo = carga_vuelo.get(clave_vuelo, 0.0)
            carga_total_tramos += carga_tramo
            capacidad_total_tramos += R['payload'][k]
            ctk += carga_tramo * distancia
            actk += R['payload'][k] * distancia
            if carga_tramo <= TOL:
                vuelos_vacios += 1
            for (kc, sc, q), registro in carga.items():
                if (kc, sc) == clave_vuelo:
                    recorrido_tkm_por_q[q] = recorrido_tkm_por_q.get(q, 0.0) + registro['x'] * distancia

    # Una tonelada es directa solo si se embarca y entrega en el mismo vuelo.
    directas_por_q = {}
    for (_, _, q), registro in carga.items():
        directa = min(float(registro['b']), float(registro['a']))
        directas_por_q[q] = directas_por_q.get(q, 0.0) + directa
    toneladas_directas = sum(directas_por_q.values())
    toneladas_multitramos = max(0.0, toneladas - toneladas_directas)

    referencia_tkm = 0.0
    recorrido_multitramos_tkm = 0.0
    referencia_multitramos_tkm = 0.0
    commodities_sin_distancia = []
    for q, entregadas_q in entregado.items():
        distancia_ref = _distancia_referencia(q[0], q[1], R['distancia'])
        if distancia_ref is None:
            commodities_sin_distancia.append(q)
            continue
        directa_q = min(directas_por_q.get(q, 0.0), entregadas_q)
        multitramos_q = max(0.0, entregadas_q - directa_q)
        referencia_tkm += entregadas_q * distancia_ref
        referencia_multitramos_tkm += multitramos_q * distancia_ref
        recorrido_multitramos_tkm += max(
            0.0, recorrido_tkm_por_q.get(q, 0.0) - directa_q * distancia_ref)

    demanda_por_dia = {d: 0.0 for d in range(1, 8)}
    servida_por_dia = {d: 0.0 for d in range(1, 8)}
    for (_, _, dia), valor in R['demanda_diaria'].items():
        demanda_por_dia[dia] += valor
    for (_, _, dia), valor in entregado.items():
        servida_por_dia[dia] += valor
    nombres_dias = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
    satisfaccion_diaria = []
    porcentajes_diarios = []
    for dia in range(1, 8):
        pct = (100.0 * servida_por_dia[dia] / demanda_por_dia[dia]
               if demanda_por_dia[dia] else 0.0)
        porcentajes_diarios.append(pct)
        satisfaccion_diaria.append({
            'dia': dia,
            'nombre': nombres_dias[dia - 1],
            'demanda_t': demanda_por_dia[dia],
            'servida_t': servida_por_dia[dia],
            'satisfaccion_pct': pct,
        })
    media_diaria = sum(porcentajes_diarios) / len(porcentajes_diarios)
    variabilidad_diaria = math.sqrt(sum((x - media_diaria) ** 2 for x in porcentajes_diarios)
                                     / len(porcentajes_diarios))
    frecuencias_cumplidas = sum(freq_real.get(od, 0) >= f for od, f in exig.items())

    kpis = {
        'margen_usd': ingresos - costo_total,
        'ingresos_usd': ingresos,
        'costo_vuelos_usd': costo_vuelos,
        'costo_handling_usd': handling,
        'costo_operacional_usd': costo_total,
        'toneladas': toneladas,
        'pct_demanda': 100.0 * toneladas / demanda_total if demanda_total else 0.0,
        'vuelos': vuelos,
        'interchanges': n_interchanges,
        'vuelos_otra_filial': sum(op_vuelo(k, l) != R['op'][k] for k in aviones for l in it.get(k, [])),
        'vuelos_por_operador': vuelos_por_operador,
        'horas_por_operador': horas_por_operador,
        'horas_operador_base': horas_operador_base,
        'pct_horas_operador_base': 100.0 * horas_operador_base / horas_bloque if horas_bloque else 100.0,
        'min_pct_horas_operador_base': min(pct_base_por_avion.values()) if pct_base_por_avion else 100.0,
        'pct_horas_operador_base_por_avion': pct_base_por_avion,
        'aviones_usados': aviones_usados,
        'horas_bloque': horas_bloque,
        'ctk': ctk,
        'actk': actk,
        'factor_ocupacion_pct': 100.0 * ctk / actk if actk else 0.0,
        'factor_ocupacion_tramos_pct': (100.0 * carga_total_tramos / capacidad_total_tramos
                                        if capacidad_total_tramos else 0.0),
        'costo_usd_por_tkm': costo_total / ctk if ctk else None,
        'costo_usd_por_tonelada': costo_total / toneladas if toneladas else None,
        'vuelos_vacios': vuelos_vacios,
        'pct_vuelos_vacios': 100.0 * vuelos_vacios / vuelos if vuelos else 0.0,
        'frecuencias_cumplidas_num': frecuencias_cumplidas,
        'frecuencias_exigidas_num': len(exig),
        'frecuencias_cumplidas': f'{frecuencias_cumplidas}/{len(exig)}',
        'toneladas_directas': toneladas_directas,
        'pct_carga_directa': 100.0 * toneladas_directas / toneladas if toneladas else 0.0,
        'toneladas_multitramos': toneladas_multitramos,
        'pct_carga_multitramos': 100.0 * toneladas_multitramos / toneladas if toneladas else 0.0,
        'satisfaccion_demanda_diaria': satisfaccion_diaria,
        'satisfaccion_diaria_media_pct': media_diaria,
        'variabilidad_diaria_pp': variabilidad_diaria,
        'rango_satisfaccion_diaria_pp': max(porcentajes_diarios) - min(porcentajes_diarios),
        'factor_desvio_global': ctk / referencia_tkm if referencia_tkm else None,
        'factor_desvio_multitramos': (recorrido_multitramos_tkm / referencia_multitramos_tkm
                                      if referencia_multitramos_tkm else None),
        'commodities_sin_distancia_referencia': len(commodities_sin_distancia),
    }

    return {
        'ok': not viol,
        'violaciones': viol,
        'ingresos': ingresos,
        'costo_vuelos': costo_vuelos,
        'handling': handling,
        'margen': ingresos - costo_vuelos - handling,
        'toneladas_entregadas': toneladas,
        'vuelos': vuelos,
        'kpis': kpis,
        'calidad_optimizacion': {
            'gap_global_disponible': False,
            'gap_global': None,
            'nota': ('El validador certifica factibilidad y recalcula KPI de una solución dada; '
                     'no genera una cota global del problema integrado.'),
        },
    }
