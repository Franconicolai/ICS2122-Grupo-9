"""
Sensibilidad del cambio de operador: ¿qué pasa si se limita el interchange?

paramteros:
  - max_cambios N: a lo más N cambios de operador en la semana (toda la flota).
  - min_base a: cada avión usado vuela al menos una fracción a de sus horas de bloque con su operador base.
  - banda_flota b: las horas de bloque de cada operador quedan entre (1-b) y (1+b) veces su participación en la flota (8 AND, 2 BRA, 2 PAC, 7 SUR de 19 aviones) aplicada a las horas totales.
  - costo_cambio c: cada cambio de operador cuesta c USD (se descuenta del margen).

Las reglas de filial son las del validador y de src/asignar_operadores.py: derechos de tráfico en los dos países
del tramo, cambio entre dos vuelos solo en un aeropuerto donde ambas filiales tienen soporte, en el borde de la
semana el avión vuelve a su operador base en tierra (borde flexible), un transbordo exige soporte de las filiales
de ambos vuelos en el aeropuerto y cada resultado se valida con src/validador.py.

Como la carga y los vuelos quedan fijos, el margen obtenido es una COTA INFERIOR del margen del escenario
"""
import csv
import os
import pickle
import sys
from collections import defaultdict

import highspy

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(RAIZ, 'src'))
from asignar_operadores import cargar_datos_operadores  # noqa: E402
from validador import validar  # noqa: E402

CORRIDA = os.path.join(RAIZ, 'data', 'results', 'RamaB_interchange_continua')
SALIDA = os.path.join(RAIZ, 'data', 'results', 'sensibilidad_operadores')


def cargar_solucion(corrida=CORRIDA):
    with open(os.path.join(corrida, 'modelo_resuelto.pkl'), 'rb') as f:
        return pickle.load(f)['solucion_carga']


def asignar_con_limites(sol, D, max_cambios=None, min_base=None, banda_flota=None, costo_cambio=0.0,
                        sin_cambio_en=(), quitar_derechos=()):
    """MILP de filiales con vuelos y carga fijos. Devuelve (itinerario con 'op', estado del solver) o (None, estado).
    sin_cambio_en: aeropuertos donde se prohíbe cambiar de filial. quitar_derechos: pares (filial, país) que se pierden."""
    ops, base, sop = D['ops'], D['base'], D['soporte']
    D = dict(D, derechos=D['derechos'] - set(quitar_derechos))
    ton = defaultdict(float)
    for c in sol['cargas']:
        ton[c['k'], int(c['s'])] += c['b']
    admit = {}
    for tr in sol['transferencias']:
        ton[tr['to_k'], int(tr['to_s'])] += float(tr['tons'])
        for clave in ((tr['from_k'], int(tr['from_s'])), (tr['to_k'], int(tr['to_s']))):
            admit[clave] = admit.get(clave, set(ops)) & {o for o in ops if (tr['airport'], o) in sop}

    def permitido(k, l, o):
        a, b = l['tramo']
        return ((o, D['pais'][a]) in D['derechos'] and (o, D['pais'][b]) in D['derechos']
                and o in admit.get((k, l['pos']), ops))

    def cambia(a, p, o):
        return p == o or (a not in sin_cambio_en and (a, p) in sop and (a, o) in sop)

    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
    h.setOptionValue('mip_rel_gap', 1e-5)
    h.setOptionValue('time_limit', 120.0)
    f, horas_k, horas_base_k, horas_op, chg_total, obj = {}, {}, {}, defaultdict(list), [], []
    legs_k = {k: sorted(v, key=lambda l: l['pos']) for k, v in sol['itinerario'].items() if v}
    for k, legs in legs_k.items():
        b, a0 = base[k], legs[0]['tramo'][0]
        n = len(legs)
        for i, l in enumerate(legs):
            dur = l['t_arr'] - l['t_dep']
            for o in ops:
                if not permitido(k, l, o):
                    continue
                if i in (0, n - 1) and not cambia(a0, b, o):   # borde: volver al base en tierra
                    continue
                f[k, i, o] = h.addBinary()
                obj.append((D['exf'][o] * dur + D['hdl'][o] * ton[k, l['pos']]) * f[k, i, o])
                horas_op[o].append(dur * f[k, i, o])
            vars_i = [f[k, i, o] for o in ops if (k, i, o) in f]
            if not vars_i:
                return None, f'{k} vuelo {i + 1} sin filial factible'
            h.addConstr(sum(vars_i) == 1)
        # transiciones entre vuelos consecutivos
        for i in range(1, n):
            a = legs[i]['tramo'][0]
            for p in ops:
                for o in ops:
                    if (k, i - 1, p) in f and (k, i, o) in f and not cambia(a, p, o):
                        h.addConstr(f[k, i - 1, p] + f[k, i, o] <= 1)
            c = h.addVariable(lb=0, ub=1)
            for o in ops:
                if (k, i - 1, o) in f:
                    h.addConstr(c >= f[k, i - 1, o] - (f[k, i, o] if (k, i, o) in f else 0))
            chg_total.append(c)
        # cambios en el borde de la semana (salir del base al inicio y volver a él al final)
        for i in (0, n - 1):
            c = h.addVariable(lb=0, ub=1)
            h.addConstr(c >= 1 - (f[k, i, b] if (k, i, b) in f else 0))
            chg_total.append(c)
        total = sum(l['t_arr'] - l['t_dep'] for l in legs)
        horas_k[k] = total
        hb = [(legs[i]['t_arr'] - legs[i]['t_dep']) * f[k, i, b] for i in range(n) if (k, i, b) in f]
        if min_base is not None:
            if not hb:
                return None, f'{k} no puede volar con su operador base'
            h.addConstr(sum(hb) >= min_base * total)
    if max_cambios is not None:
        h.addConstr(sum(chg_total) <= max_cambios)
    if banda_flota is not None:
        H = sum(horas_k.values())
        flota = defaultdict(int)
        for k in base:
            flota[base[k]] += 1
        for o in ops:
            meta = H * flota[o] / len(base)
            expr = sum(horas_op[o]) if horas_op[o] else 0
            h.addConstr(expr <= (1 + banda_flota) * meta)
            h.addConstr(expr >= (1 - banda_flota) * meta)
    # desempate: 1 USD por cambio, para no agregar cambios que no ahorran nada (no se descuenta del margen)
    h.minimize(sum(obj) + (costo_cambio + 1.0) * sum(chg_total))
    estado = h.getModelStatus()
    if estado not in (highspy.HighsModelStatus.kOptimal, highspy.HighsModelStatus.kTimeLimit) or h.getInfo().primal_solution_status != 2:
        return None, h.modelStatusToString(estado)
    sol_x = h.getSolution().col_value
    it = {}
    for k, legs in sol['itinerario'].items():
        it[k] = []
        for i, l in enumerate(sorted(legs, key=lambda l: l['pos'])):
            o = next(o for o in ops if (k, i, o) in f and sol_x[f[k, i, o].index] > 0.5)
            it[k].append({**{c: v for c, v in l.items() if c != 'op'}, 'op': o})
    return it, h.modelStatusToString(estado)


def resumir(it, D):
    """Cambios de operador (como src/asignar_operadores.py, con borde flexible) y uso por filial."""
    base = D['base']
    cambios, vuelos_op, horas_op, min_share = 0, defaultdict(int), defaultdict(float), 1.0
    for k, legs in it.items():
        if not legs:
            continue
        seq = [l['op'] for l in legs]
        cambios += sum(seq[i] != seq[i - 1] for i in range(1, len(seq))) + (seq[0] != base[k]) + (seq[-1] != base[k])
        tot = sum(l['t_arr'] - l['t_dep'] for l in legs)
        hb = sum(l['t_arr'] - l['t_dep'] for l in legs if l['op'] == base[k])
        min_share = min(min_share, hb / tot)
        for l in legs:
            vuelos_op[l['op']] += 1
            horas_op[l['op']] += l['t_arr'] - l['t_dep']
    return cambios, vuelos_op, horas_op, min_share


# (familia, nombre, parámetros). El orden de esta lista es el orden de la tabla y del gráfico.
ESCENARIOS = [('Control', 'Solución final (sin límite)', {})]
ESCENARIOS += [('Límite de cambios', f'Máx. {n} cambios', {'max_cambios': n}) for n in (40, 30, 20, 10, 0)]
ESCENARIOS += [('Uso del operador base', f'≥ {int(a * 100)} % horas con operador base', {'min_base': a})
               for a in (0.5, 0.8)]
ESCENARIOS += [('Uso del operador base', '≥ 80 % base y máx. 20 cambios', {'min_base': 0.8, 'max_cambios': 20})]
ESCENARIOS += [('Uso del operador base', f'Flota por operador ±{int(b * 100)} %', {'banda_flota': b})
               for b in (0.5, 0.3)]
ESCENARIOS += [('Uso del operador base', 'Flota ±30 % y máx. 20 cambios', {'banda_flota': 0.3, 'max_cambios': 20})]
ESCENARIOS += [('Costo por cambio', f'{c:,} USD por cambio'.replace(',', '.'), {'costo_cambio': c})
               for c in (5000, 10000, 21300, 30000, 50000)]
ESCENARIOS += [('Regulatorio', 'Sin cambios de filial en MIA', {'sin_cambio_en': {'MIA'}}),
               ('Regulatorio', 'PAC pierde derechos en Ecuador', {'quitar_derechos': [('PAC', 'Ecuador')]}),
               ('Regulatorio', 'PAC pierde derechos en Colombia', {'quitar_derechos': [('PAC', 'Colombia')]})]

MARGEN_CASO_BASE = 5_804_785  # caso base v3, mismo validador (Capítulo 8 del informe)


def correr():
    """Resuelve cada escenario, lo valida y escribe resumen_operadores.csv."""
    D = cargar_datos_operadores()
    sol = cargar_solucion()
    os.makedirs(SALIDA, exist_ok=True)
    filas = []
    for familia, nombre, kw in ESCENARIOS:
        it, estado = asignar_con_limites(sol, D, **kw)
        if it is None:
            print(f'{nombre:40s} sin solución ({estado})', flush=True)
            filas.append({'familia': familia, 'escenario': nombre, 'estado': f'sin solución: {estado}'})
            continue
        val = validar(dict(sol, itinerario=it), {'ttr_h': sol.get('ttr_h', 2.0)})
        cambios, vop, hop, min_share = resumir(it, D)
        c = kw.get('costo_cambio', 0.0)
        H = sum(hop.values())
        fila = {'familia': familia, 'escenario': nombre,
                'estado': 'ok' if val['ok'] else 'violaciones: ' + '; '.join(val['violaciones'][:3]),
                'margen_usd': round(val['margen'] - c * cambios), 'margen_operacional_usd': round(val['margen']),
                'costo_cambios_usd': round(c * cambios), 'cambios': cambios,
                **{f'vuelos_{o}': vop[o] for o in D['ops']},
                **{f'pct_horas_{o}': round(100 * hop[o] / H, 1) for o in D['ops']},
                'min_pct_horas_base_avion': round(100 * min_share, 1), 'solver': estado}
        filas.append(fila)
        print(f"{nombre:40s} margen {fila['margen_usd']:>11,} | cambios {cambios:3d} | "
              f"PAC {fila['pct_horas_PAC']:5.1f} % horas | válido {val['ok']} | {estado}", flush=True)
    campos = list(next(f for f in filas if f.get('estado') == 'ok'))
    with open(os.path.join(SALIDA, 'resumen_operadores.csv'), 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=campos, restval='')
        w.writeheader()
        w.writerows(filas)


def _leer_resumen():
    with open(os.path.join(SALIDA, 'resumen_operadores.csv'), encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


def _coma(x, dec=2):
    return f'{x:.{dec}f}'.replace('.', ',')


def grafico(nombre_archivo='margen_limites_operador.png'):
    """Barras horizontales del margen por escenario, agrupadas por familia."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    filas = [f for f in _leer_resumen() if f['estado'] == 'ok' and f['familia'] != 'Control']
    base = next(float(f['margen_usd']) for f in _leer_resumen() if f['familia'] == 'Control') / 1e6
    fig, ax = plt.subplots(figsize=(8, 8.2))
    y, ticks, etiquetas, familia_actual = 0, [], [], None
    for f in filas:
        if f['familia'] != familia_actual:
            familia_actual = f['familia']
            ax.text(5.0, y, familia_actual, fontsize=10, fontweight='bold', va='center')
            y += 1
        v = float(f['margen_usd']) / 1e6
        ax.barh(y, v - 5.0, left=5.0, height=0.62, color='#257de0')
        ax.text(v - 0.03, y, _coma(v), va='center', ha='right', fontsize=8, color='white', fontweight='bold')
        ax.text(7.95, y, f['cambios'], va='center', ha='right', fontsize=8)
        ticks.append(y)
        etiquetas.append(f['escenario'])
        y += 1
    ax.text(7.95, -1.0, 'cambios\nde filial', ha='right', fontsize=8, color='#666666')
    ax.axvline(base, color='#191919', lw=1, ls='--')
    ax.text(base - 0.02, -1.0, f'solución final\n{_coma(base)}', ha='right', fontsize=8, color='#666666')
    cb = MARGEN_CASO_BASE / 1e6
    ax.axvline(cb, color='#666666', lw=1, ls=':')
    ax.text(cb + 0.02, -1.0, f'caso base\n{_coma(cb)}', ha='left', fontsize=8, color='#666666')
    ax.set_yticks(ticks)
    ax.set_yticklabels(etiquetas, fontsize=8.5)
    ax.set_xlim(5.0, 8.0)
    ax.set_ylim(y - 0.4, -1.9)
    ax.set_xticks([5, 5.5, 6, 6.5, 7, 7.5])
    ax.set_xticklabels([_coma(t, 1) for t in (5, 5.5, 6, 6.5, 7, 7.5)])
    ax.set_xlabel('Margen neto semanal (millones de USD)', fontsize=9)
    for lado in ('top', 'right', 'left'):
        ax.spines[lado].set_visible(False)
    ax.spines['bottom'].set_color('#999999')
    ax.tick_params(axis='y', length=0)
    ax.tick_params(axis='x', labelsize=8, colors='#666666')
    ax.grid(axis='x', color='#e6e6e6', lw=0.6)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(os.path.join(SALIDA, nombre_archivo), dpi=240)
    plt.close(fig)


def tabla_latex(nombre_archivo='tabla_operadores.tex'):
    """Tabla para el informe (requiere \\usepackage{booktabs})."""
    filas = _leer_resumen()
    base = next(float(f['margen_usd']) for f in filas if f['familia'] == 'Control')
    lineas = [r'\begin{table}[H]', r'\centering',
              r'\caption{Margen con límites al cambio de operador (vuelos y carga fijos; cotas inferiores).}',
              r'\label{tab:sens_operadores}', r'\small',
              r'\begin{tabular}{llrrrr}', r'\toprule',
              r'Familia & Escenario & Margen (MUSD) & $\Delta$ vs. final & Cambios & Horas PAC \\', r'\midrule']
    familia_actual = None
    for f in filas:
        fam = f['familia'] if f['familia'] != familia_actual else ''
        if f['familia'] != familia_actual and familia_actual is not None:
            lineas.append(r'\midrule')
        familia_actual = f['familia']
        esc = f['escenario'].replace('%', r'\%').replace('≥', r'$\geq$').replace('±', r'$\pm$')
        if f['estado'] != 'ok':
            lineas.append(f'{fam} & {esc} & \\multicolumn{{4}}{{c}}{{infactible con estos vuelos}} \\\\')
            continue
        m = float(f['margen_usd'])
        delta = '--' if f['familia'] == 'Control' else _coma(100 * (m / base - 1), 1) + r'\,\%'
        lineas.append(f"{fam} & {esc} & {_coma(m / 1e6)} & {delta} & {f['cambios']} & "
                      f"{_coma(float(f['pct_horas_PAC']), 1)}\\,\\% \\\\")
    lineas += [r'\bottomrule', r'\end{tabular}', r'\end{table}']
    with open(os.path.join(SALIDA, nombre_archivo), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lineas) + '\n')


def main():
    if '--solo-salidas' not in sys.argv:
        correr()
    grafico()
    tabla_latex()
    print(f'Resultados en {SALIDA}')


if __name__ == '__main__':
    main()