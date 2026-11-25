"""Carga de datos crudos (CSV) para el modelo integrado.

Todo el modelo se alimenta de los CSV originales para que los resultados sean
reproducibles sin depender de la base SQLite del repositorio.
"""
import csv
import math
from datetime import datetime
from pathlib import Path

SEMANA_INICIO = datetime(2026, 3, 2)  # lunes 00:00 UTC (ops_rules.yaml)
HORAS_SEMANA = 168
OPS = ["AND", "BRA", "PAC", "SUR"]

# Constantes de ops_rules.yaml
TAT_DEFECTO_H = 70 / 60
TAT_TECNICA_H = 50 / 60
AEROPUERTOS_TECNICOS = {"PTY", "SID"}
MAX_BLOQUE_H = 9.0
MIN_TON_VUELO = 10.0
TTR_H = 2.0  # supuesto del equipo (informe 2), sensibilidad pendiente


def _leer(ruta):
    with open(ruta, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def cargar(dir_datos="data"):
    d = Path(dir_datos)
    paises = {r["iata"]: r["country"] for r in _leer(d / "airports.csv")}
    derechos = {(r["operator"], r["country"]): int(r["allowed"])
                for r in _leer(d / "traffic_rights.csv")}
    interchange = {r["airport"]: {o: int(r[o]) for o in OPS}
                   for r in _leer(d / "interchange_airports.csv")}
    tramos = {(r["origin"], r["dest"]): float(r["block_hours"])
              for r in _leer(d / "legs_catalog.csv")}
    dist = {(r["origin"], r["dest"]): float(r["distance_km"])
            for r in _leer(d / "legs_catalog.csv")}
    flota = {r["aircraft_id"]: (r["operator"], float(r["payload_tons"]))
             for r in _leer(d / "fleet.csv")}
    mant = []
    for r in _leer(d / "maintenance.csv"):
        s = (datetime.fromisoformat(r["start_datetime"]) - SEMANA_INICIO).total_seconds() / 3600
        e = (datetime.fromisoformat(r["end_datetime"]) - SEMANA_INICIO).total_seconds() / 3600
        mant.append({"avion": r["aircraft_id"], "aeropuerto": r["airport"], "ini_h": s, "fin_h": e})
    tasa = {r["airport"]: float(r["fee_usd"]) for r in _leer(d / "landing_fees.csv")}
    cp = {}
    for r in _leer(d / "cost_params.csv"):
        cp[(r["param"], r["operator"])] = float(r["value"])
    combustible_h = cp[("fuel_burn_gal_per_hour", "ALL")] * cp[("fuel_price_usd_per_gal", "ALL")]
    costo_h = {o: combustible_h + cp[("ex_fuel_usd_per_block_hour", o)] for o in OPS}
    handling = {o: cp[("handling_usd_per_ton", o)] for o in OPS}

    dem = {}
    for r in _leer(d / "demand_weekly.csv"):
        dem[(r["origin"], r["dest"])] = {
            "tons": float(r["tons_week"]),
            "tarifa_usd_t": 1000 * float(r["tariff_usd_per_kg"]),
            "freq_min": int(r["min_weekly_freq"]),
        }
    dias = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    diaria = {}
    for r in _leer(d / "demand_daily.csv"):
        diaria[(r["origin"], r["dest"])] = [float(r[x]) for x in dias]

    return {
        "paises": paises, "derechos": derechos, "interchange": interchange,
        "tramos": tramos, "dist": dist, "flota": flota, "mant": mant,
        "tasa": tasa, "costo_h": costo_h, "handling": handling,
        "dem": dem, "diaria": diaria,
    }


def operador_puede(datos, o, a, b):
    """Derechos de tráfico en ambos países y duración de bloque <= 9 h."""
    p = datos["paises"]; r = datos["derechos"]
    return (r[(o, p[a])] == 1 and r[(o, p[b])] == 1
            and datos["tramos"][(a, b)] <= MAX_BLOQUE_H + 1e-9)


def recortar(datos, aeropuertos=None, aviones=None):
    """Sub-instancia: solo ciertos aeropuertos y/o aviones (para pruebas)."""
    out = dict(datos)
    if aeropuertos is not None:
        A = set(aeropuertos)
        out["tramos"] = {k: v for k, v in datos["tramos"].items() if k[0] in A and k[1] in A}
        out["dist"] = {k: v for k, v in datos["dist"].items() if k in out["tramos"]}
        out["dem"] = {k: v for k, v in datos["dem"].items() if k[0] in A and k[1] in A}
        out["diaria"] = {k: v for k, v in datos["diaria"].items() if k in out["dem"]}
        out["mant"] = [m for m in datos["mant"] if m["aeropuerto"] in A]
    if aviones is not None:
        out["flota"] = {k: v for k, v in datos["flota"].items() if k in aviones}
        out["mant"] = [m for m in out["mant"] if m["avion"] in aviones]
    return out