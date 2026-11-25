"""KPIs del problema (independientes de la metodología de solución).

Se calculan SOLO a partir de una solución (itinerario de vuelos + manifiesto de carga) y de los datos del problema.
Sirven igual para el modelo y para el caso base: ninguna variable ni dual del modelo interviene.

Formato de la solución
  vuelos      : lista de dicts con  avion, operador, origen, destino, carga_t, payload_t   (un dict por vuelo operado)
  manifiesto  : lista de dicts con  origen, destino, dia (0=lun..6=dom), ton, tramos (cadena de vuelos que recorre la
                carga, en orden), op_embarque (operador del primer vuelo de la cadena), cambia_operador (bool: el avión
                cambia de operador a mitad de la cadena con la carga a bordo)

Uso por línea de comandos (recalcula los KPIs desde los CSV que exporta el modelo):
  python kpis.py resultados_cg/itinerario.csv resultados_cg/carga.csv [--datos data]
"""
import csv
import heapq
import json
import math
import sys
from collections import defaultdict

from datos import cargar, OPS

TOL = 1e-6


def _dist_minima(datos):
    """Distancia mínima (km) entre pares de aeropuertos por el catálogo de tramos (Dijkstra)."""
    ady = defaultdict(list)
    for (a, b), d in datos["dist"].items():
        ady[a].append((b, d))
    cache = {}

    def desde(o):
        if o in cache:
            return cache[o]
        best = {o: 0.0}
        pq = [(0.0, o)]
        while pq:
            d, a = heapq.heappop(pq)
            if d > best.get(a, math.inf):
                continue
            for b, w in ady[a]:
                if d + w < best.get(b, math.inf):
                    best[b] = d + w
                    heapq.heappush(pq, (d + w, b))
        cache[o] = best
        return best
    return desde


def calcular_kpis(datos, vuelos, manifiesto):
    dem, diaria, hd = datos["dem"], datos["diaria"], datos["handling"]
    tasa, costo_h, beta, dist = datos["tasa"], datos["costo_h"], datos["tramos"], datos["dist"]
    flota = datos["flota"]

    # ---------------- economía ----------------
    ingresos = sum(m["ton"] * dem[(m["origen"], m["destino"])]["tarifa_usd_t"] for m in manifiesto)
    handling = sum(m["ton"] * hd[m["op_embarque"]] for m in manifiesto)          # solo al subir la carga
    costo_vuelos = sum(costo_h[v["operador"]] * beta[(v["origen"], v["destino"])] + tasa[v["destino"]] for v in vuelos)
    costo_total = costo_vuelos + handling
    margen = ingresos - costo_total

    # ---------------- servicio ----------------
    ton = sum(m["ton"] for m in manifiesto)
    dem_total = sum(sum(v) for v in diaria.values())
    pot = sum(dem[od]["tarifa_usd_t"] * sum(v) for od, v in diaria.items())
    por_dia = [0.0] * 7
    for m in manifiesto:
        por_dia[m["dia"]] += m["ton"]
    dem_dia = [sum(v[d] for v in diaria.values()) for d in range(7)]
    id_dia = [100.0 * por_dia[d] / dem_dia[d] if dem_dia[d] > 0 else 0.0 for d in range(7)]
    media = sum(id_dia) / 7
    sigma_dia = math.sqrt(sum((x - media) ** 2 for x in id_dia) / 7)

    # ---------------- flota ----------------
    horas = sum(beta[(v["origen"], v["destino"])] for v in vuelos)
    ctk = sum(v["carga_t"] * dist[(v["origen"], v["destino"])] for v in vuelos)
    actk = sum(v["payload_t"] * dist[(v["origen"], v["destino"])] for v in vuelos)
    vacios = sum(1 for v in vuelos if v["carga_t"] <= TOL)
    llenos = sum(1 for v in vuelos if v["carga_t"] >= v["payload_t"] - TOL)         # vuelos al 100 % del payload
    usados = len({v["avion"] for v in vuelos})
    h_mant = sum(m["fin_h"] - m["ini_h"] for m in datos["mant"] if m["avion"] in flota)
    horas_disp = 168.0 * len(flota) - h_mant

    # ---------------- composición ----------------
    directa = sum(m["ton"] for m in manifiesto if len(m["tramos"]) == 1)
    through = sum(m["ton"] for m in manifiesto if len(m["tramos"]) >= 2)
    through_cambio = sum(m["ton"] for m in manifiesto if len(m["tramos"]) >= 2 and m["cambia_operador"])
    desde = _dist_minima(datos)
    tkm_real = tkm_ref = 0.0
    for m in manifiesto:
        km = sum(dist[f] for f in m["tramos"])
        ref = dist.get((m["origen"], m["destino"]), desde(m["origen"]).get(m["destino"], km))
        tkm_real += m["ton"] * km
        tkm_ref += m["ton"] * ref
    por_avion = defaultdict(list)
    for v in vuelos:
        por_avion[v["avion"]].append(v)
    cambios = sum(1 for k, vs in por_avion.items() for a, b in zip(vs, vs[1:]) if a["operador"] != b["operador"])

    div = lambda a, b: a / b if b else 0.0
    return {
        # --- indicador principal ---
        "margen_neto_usd": margen,
        # --- economía (desagregada) ---
        "ingresos_usd": ingresos, "costo_vuelos_usd": costo_vuelos, "costo_handling_usd": handling,
        "costo_operacional_usd": costo_total,
        # --- servicio ---
        "toneladas_entregadas": ton, "demanda_total_t": dem_total,
        "demanda_atendida_pct": 100 * div(ton, dem_total),
        "ingreso_capturado_pct": 100 * div(ingresos, pot), "ingreso_no_capturado_usd": pot - ingresos,
        # --- eficiencia ---
        "costo_por_tonelada_usd": div(costo_total, ton),
        "costo_por_tkm_usd": div(costo_total, sum(m["ton"] * sum(dist[f] for f in m["tramos"]) for m in manifiesto)),
        "margen_por_hora_bloque_usd": div(margen, horas),
        # --- uso de la flota ---
        "factor_ocupacion_pct": 100 * div(ctk, actk),
        "vuelos": len(vuelos), "vuelos_vacios": vacios, "vuelos_vacios_pct": 100 * div(vacios, len(vuelos)),
        "vuelos_al_100pct": llenos,
        "horas_bloque": horas, "aviones_usados": usados, "aviones_flota": len(flota),
        "utilizacion_flota_pct": 100 * div(horas, horas_disp),
        # --- composición y diagnóstico (no son criterios de desempeño) ---
        "ton_directa": directa, "ton_through": through, "ton_through_cambio_operador": through_cambio,
        "pct_through": 100 * div(through, ton), "cambios_operador": cambios,
        "servicio_por_dia_pct": id_dia, "sigma_servicio_dia_pp": sigma_dia,
        "factor_desvio": div(tkm_real, tkm_ref),
    }


def _leer_csv(ruta):
    with open(ruta, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def cargar_solucion(ruta_itinerario, ruta_carga, datos):
    vuelos = [dict(avion=r["avion"], operador=r["operador"], origen=r["origen"], destino=r["destino"],
                   carga_t=float(r["carga_t"]), payload_t=datos["flota"][r["avion"]][1])
              for r in _leer_csv(ruta_itinerario)]
    manifiesto = []
    for r in _leer_csv(ruta_carga):
        tr = tuple(tuple(x.split("-")) for x in r["tramos"].split(">"))
        manifiesto.append(dict(origen=r["origen"], destino=r["destino"], dia=int(r["dia"]), ton=float(r["ton"]),
                               tramos=tr, op_embarque=r["op_embarque"],
                               cambia_operador=r["cambia_operador"] in ("1", "True", "true")))
    return vuelos, manifiesto


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    d = "data"
    if "--datos" in sys.argv:
        d = sys.argv[sys.argv.index("--datos") + 1]
        args = [a for a in args if a != d]
    datos = cargar(d)
    v, m = cargar_solucion(args[0], args[1], datos)
    print(json.dumps(calcular_kpis(datos, v, m), indent=2))