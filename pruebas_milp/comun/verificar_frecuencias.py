"""Revisa si las frecuencias mínimas de una instancia se pueden cumplir, con un modelo solo de rotaciones (sin carga).

Arma la red espacio-tiempo de cada avión (vuelos, esperas, una vuelta por horizonte, ventana de mantenimiento) y exige
las frecuencias mínimas. Lo hace en dos versiones:

- optimista (relajación, como modelo_integrado_espacio_tiempo.py --optimista): cada vuelo dura
  floor((bloque + TAT) / DT) bloques. Si es infactible, NINGUNA solución en tiempo continuo cumple las frecuencias;
- pesimista (como la heurística): ceil((bloque + TAT) / DT). Si es factible, existe una solución real que las cumple.

Si la optimista es infactible, se buscan las frecuencias a quitar: el mínimo de frecuencias incumplidas (con
holguras), que es el ajuste más chico que deja la instancia factible.

Usa los derechos de la filial base de cada avión (la heurística arma las rotaciones sin interchanges); con
--interchange, los de cualquier filial.

Uso, desde la raíz del repositorio (con RAW, DIAS_PRUEBA y H_PRUEBA de la instancia):
    python pruebas_milp/comun/verificar_frecuencias.py --dt 0.25
    python pruebas_milp/comun/verificar_frecuencias.py --dt 0.25 --quitar   # deja en 0 las frecuencias imposibles
"""
import csv
import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gurobi_model as gm  # noqa: E402
import gurobipy as gp  # noqa: E402
from gurobipy import GRB  # noqa: E402


def modelo_rotaciones(datos, dt, optimista, holguras=False):
    K, E, tau, TAT = datos['K'], datos['E'], datos['tau_e'], datos['TAT_e']
    H = gm.H
    T = int(round(H / dt))
    tat_max = max(TAT.values())
    if optimista:
        dur = {e: math.floor((tau[e] + TAT[e]) / dt + 1e-9) for e in E}
    else:
        dur = {e: max(1, math.ceil((tau[e] + TAT[e]) / dt - 1e-9)) for e in E}
    m = gp.Model('rotaciones')
    m.Params.OutputFlag = 0
    z, sale, llega, corte = {}, {}, {}, {k: [] for k in K}
    for k in K:
        for e in datos['Ek'][k]:
            ultimo = int(math.floor((H - tau[e]) / dt + 1e-9)) if optimista else T - dur[e]
            for t in range(ultimo + 1):
                v = m.addVar(vtype=GRB.BINARY)
                z[k, e, t] = v
                sale.setdefault((k, e[0], t), []).append(v)
                llega.setdefault((k, e[1], (t + dur[e]) % T), []).append(v)
                if t + dur[e] >= T:
                    corte[k].append(v)
    u = {k: m.addVar(vtype=GRB.BINARY) for k in K}
    for k in K:
        aps = sorted({a for e in datos['Ek'][k] for a in e} | {datos['mant'][k][0]})
        g = {(a, t): m.addVar(ub=1) for a in aps for t in range(T)}
        for a in aps:
            for t in range(T):
                m.addConstr(gp.quicksum(llega.get((k, a, t), [])) + g[a, (t - 1) % T]
                            == gp.quicksum(sale.get((k, a, t), [])) + g[a, t])
        m.addConstr(gp.quicksum(g[a, T - 1] for a in aps) + gp.quicksum(corte[k]) == u[k])
        ap_m, h0, h1 = datos['mant'][k]
        if optimista:
            bloques = range(int(math.ceil((h0 + tat_max) / dt - 1e-9)), int(math.floor(h1 / dt + 1e-9)))
        else:
            bloques = range(int(math.floor(h0 / dt)), int(math.ceil(h1 / dt)))
        for t in bloques:
            m.addConstr(g[ap_m, t % T] >= u[k])
    falta = {}
    for od, f in datos['f_od'].items():
        expr = gp.quicksum(v for (k, e, t), v in z.items() if e == od)
        if holguras:
            falta[od] = m.addVar(ub=f, vtype=GRB.INTEGER)
            expr += falta[od]
        m.addConstr(expr >= f)
    if holguras:
        m.setObjective(gp.quicksum(falta.values()), GRB.MINIMIZE)
    m.optimize()
    return m, falta


def quitar_frecuencias(quitar, args):
    """Deja en 0 la frecuencia mínima de esos pares en demand_weekly.csv y lo anota en INSTANCIA.md."""
    ruta = os.path.join(gm.RAW, 'demand_weekly.csv')
    with open(ruta, encoding='utf-8', newline='') as fh:
        filas = list(csv.DictReader(fh))
    for r in filas:
        if (r['origin'], r['dest']) in quitar:
            r['min_weekly_freq'] = '0'
    with open(ruta, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    with open(os.path.join(gm.RAW, 'INSTANCIA.md'), 'a', encoding='utf-8', newline='\n') as fh:
        fh.write(f'- Frecuencias quitadas además por `verificar_frecuencias.py --dt {args.dt:g} --quitar`: '
                 + ', '.join(f'{o}-{d}' for o, d in quitar)
                 + '. Cada una es posible por separado, pero no todas juntas: la red optimista (una relajación) con '
                   'todas las frecuencias es infactible, y este es el mínimo de frecuencias a quitar para que sea '
                   'factible.\n')
    print(f'  quitadas en {ruta}; vuelva a correr el script para revisar la instancia nueva')


def main():
    ap = argparse.ArgumentParser(description='¿Se pueden cumplir las frecuencias mínimas de la instancia?')
    ap.add_argument('--dt', type=float, default=0.25, help='horas por bloque (por defecto 0.25)')
    ap.add_argument('--interchange', action='store_true', help='derechos de cualquier filial')
    ap.add_argument('--quitar', action='store_true',
                    help='si la versión optimista es infactible, deja en 0 (en demand_weekly.csv de RAW) el mínimo de '
                         'frecuencias que la hace factible y lo anota en INSTANCIA.md')
    args = ap.parse_args()
    gm.INTERCHANGE = args.interchange
    datos = gm.cargar_datos()
    print(f'Instancia {gm.RAW} | H = {gm.H:g} h | DT = {args.dt:g} h | {len(datos["f_od"])} frecuencias mínimas | '
          f'derechos de {"cualquier filial" if args.interchange else "la filial base"}')
    for optimista in (True, False):
        m, _ = modelo_rotaciones(datos, args.dt, optimista)
        nombre = 'optimista (relajación)' if optimista else 'pesimista (como la heurística)'
        print(f'  {nombre}: {"FACTIBLE" if m.SolCount else "INFACTIBLE"}')
        if optimista and not m.SolCount:
            m2, falta = modelo_rotaciones(datos, args.dt, True, holguras=True)
            quitar = sorted(od for od, v in falta.items() if v.X > 0.5)
            print(f'  -> ninguna solución real cumple todas. Mínimo a quitar ({len(quitar)}): '
                  + ', '.join(f'{o}-{d}' for o, d in quitar))
            if args.quitar:
                quitar_frecuencias(quitar, args)
                return


if __name__ == '__main__':
    main()
