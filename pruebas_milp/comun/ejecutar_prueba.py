"""Orquesta una prueba completa (heurística -> interchanges -> LNS -> MILP) para 1, 2 o 3 días.

Por defecto corre el LNS y la COTA OPTIMISTA: la red espacio-tiempo optimista
(modelo_integrado_espacio_tiempo.py --optimista), una relajación del problema en tiempo continuo cuya cota es una cota
superior real del margen. Con ella, la pérdida de la heurística y del LNS queda acotada por un gap verdadero. El MILP
exacto en tiempo continuo se quedó sin memoria en 32 GB en 1 y en 2 días, así que solo corre si se pide
(--modelo exacto).

Las carpetas ``2_dias`` y ``3_dias`` tienen un ``ejecutar.py`` que llama a ``correr(D)`` de este módulo.
Todos los procesos hijos reciben ``RAW``, ``DIAS_PRUEBA`` y ``H_PRUEBA`` apuntando a la instancia elegida, de modo
que la heurística y el MILP vean exactamente los mismos datos, frecuencias, mantenimiento y borde.

Ejemplos, desde la raíz del repositorio:
    python pruebas_milp/2_dias/ejecutar.py
    python pruebas_milp/3_dias/ejecutar.py --estimar
    python pruebas_milp/2_dias/ejecutar.py --modelo sin_transbordos --tiempo-milp 3600
    python pruebas_milp/2_dias/ejecutar.py --solo-milp --modelo lns          # sólo el LNS, desde la heurística

El LNS (busqueda_por_avion.py) y el MILP exacto parten de la misma solución inicial y resuelven el mismo modelo
(tiempo continuo, filiales exactas, borde flexible, mismo s_max): el LNS lo hace por vecindarios, el MILP de una vez.
"""
import argparse
import json
import os
import subprocess
import sys

COMUN = os.path.dirname(os.path.abspath(__file__))
PRUEBAS = os.path.dirname(COMUN)


def _ejecutar(comando, env, descripcion):
    print(f'\n>>> {descripcion}\n$ ' + ' '.join(f'"{c}"' if ' ' in c else c for c in comando), flush=True)
    subprocess.run(comando, check=True, cwd=COMUN, env=env)


def correr(dias_default, argv=None):
    ap = argparse.ArgumentParser(description=f'Prueba de horizonte reducido (por defecto {dias_default} días).')
    ap.add_argument('--dias', type=int, default=dias_default, choices=(1, 2, 3))
    ap.add_argument('--dt', default='2', help='horas por bloque de la heurística; por defecto 2')
    ap.add_argument('--tlim-heuristica', type=float, default=1800, help='segundos del paso 1 (por defecto 1800)')
    ap.add_argument('--tlim-op', type=float, default=420, help='segundos por operador (por defecto 420)')
    ap.add_argument('--tiempo-milp', type=float, default=7200, help='segundos del MILP sin transbordos (7200)')
    ap.add_argument('--tiempo-exacto', type=float, default=43200, help='segundos del MILP exacto (43200 = 12 h)')
    ap.add_argument('--norel', type=float, default=1800, help='segundos de NoRel antes de la raíz (1800)')
    ap.add_argument('--modelo', choices=('ambos', 'sin_transbordos', 'exacto', 'lns', 'cota'), default='ambos',
                    help='ambos (por defecto): LNS y cota optimista; o sólo uno de ellos. exacto (MILP exacto en '
                         'tiempo continuo) y sin_transbordos sólo se corren si se piden')
    ap.add_argument('--dt-cota', type=float, default=None,
                    help='horas por bloque de la red optimista (cota superior); por defecto 0.25 en 1 día, 0.5 en 2 '
                         'días y 1 en 3 días (~13-14 M de variables en 1 y 2 días)')
    ap.add_argument('--tiempo-cota', type=float, default=None,
                    help='segundos de Gurobi para la cota optimista; por defecto los de --tiempo-exacto')
    ap.add_argument('--relajacion-cota', action='store_true',
                    help='cota optimista con solo la relajación lineal (más rápida y más floja, pero igual válida)')
    ap.add_argument('--sin-lns', action='store_true', help='con --modelo ambos, omite el LNS')
    ap.add_argument('--vecindario-lns', default='ventana,avion,par', help='niveles de vecindario del LNS')
    ap.add_argument('--ventana-h', type=float, default=12, help='LNS: horas de cada ventana (12)')
    ap.add_argument('--ventana-paso', type=float, default=6, help='LNS: paso entre ventanas en horas (6)')
    ap.add_argument('--tiempo-lns', type=float, default=240, help='LNS: segundos de Gurobi por vecindario (240)')
    ap.add_argument('--norel-lns', type=float, default=60, help='LNS: segundos de NoRel por vecindario (60)')
    ap.add_argument('--horas-lns', type=float, default=None,
                    help='LNS: horas máximas de búsqueda; por defecto las mismas del MILP exacto (--tiempo-exacto)')
    ap.add_argument('--vueltas-lns', type=int, default=50, help='LNS: vueltas máximas sobre los vecindarios (50)')
    ap.add_argument('--solo-heuristica', action='store_true')
    ap.add_argument('--solo-milp', action='store_true')
    ap.add_argument('--estimar', action='store_true', help='solo imprime el tamaño del MILP exacto, sin resolverlo')
    ap.add_argument('--solo-verificar', action='store_true', help='arma el MILP sin transbordos y verifica el start')
    args = ap.parse_args(argv)

    D = args.dias
    H = 24 * D
    if args.dt_cota is None:
        args.dt_cota = {1: 0.25, 2: 0.5, 3: 1.0}[D]
    carpeta = os.path.join(PRUEBAS, f'{D}_dias')
    raw = os.path.join(carpeta, 'data', 'raw')
    resultados = os.path.join(carpeta, 'resultados')
    os.makedirs(resultados, exist_ok=True)
    cfg_path = os.path.join(raw, 'config_prueba.json')
    if not os.path.exists(cfg_path):
        raise SystemExit(f'Faltan datos en {raw}. Ejecute antes: python pruebas_milp/comun/generar_datos_prueba.py')
    with open(cfg_path, encoding='utf-8') as fh:
        cfg = json.load(fh)
    s_max = str(cfg['s_max_seguro'])

    env = os.environ.copy()
    env.update({
        'RAW': raw,
        'DIAS_PRUEBA': str(D),
        'H_PRUEBA': str(H),
        'SOLVER': env.get('SOLVER', 'gurobi'),
        'DT': str(args.dt),
        'TLIM': str(args.tlim_heuristica),
        'TLIM_OP': str(args.tlim_op),
        'GAP': env.get('GAP', '0.001'),
        'BORDE': 'flexible',
        'PYTHONIOENCODING': 'utf-8',
    })
    py = sys.executable
    basica = os.path.join(resultados, f'heuristica_dt{args.dt}')
    con_interchange = basica + '_interchange'

    if not args.solo_milp:
        if not os.path.exists(os.path.join(basica, 'indicadores_kpi.json')):
            _ejecutar([py, os.path.join(COMUN, 'correr_heuristica.py'),
                       '--salida', basica, '--dt', str(args.dt),
                       '--tlim', str(args.tlim_heuristica), '--tlim-op', str(args.tlim_op),
                       '--solver', 'gurobi',
                       '--descripcion', f'Instancia de {D} días ({H} h), heurística de tres pasos'],
                      env, f'[1/4] Heurística de {D} días')
        else:
            print(f'\n[1/4] Heurística ya existe, se reutiliza: {basica}')
        if not os.path.exists(os.path.join(con_interchange, 'indicadores_kpi.json')):
            _ejecutar([py, os.path.join(COMUN, 'reasignar_operadores.py'),
                       '--corrida', basica, '--salida', con_interchange,
                       '--borde', 'flexible', '--iteraciones', '5'],
                      env, f'[2/4] Interchanges sobre los vuelos de {D} días')
        else:
            print(f'\n[2/4] Interchanges ya existen, se reutilizan: {con_interchange}')

    start = con_interchange if os.path.exists(os.path.join(con_interchange, 'indicadores_kpi.json')) else basica
    if args.solo_heuristica:
        print(f'\nListo. Resultados de la heurística en {resultados}')
        return
    solo_estimar_cota = args.estimar and args.modelo in ('cota', 'ambos')
    if not os.path.exists(os.path.join(start, 'indicadores_kpi.json')) and not solo_estimar_cota:
        raise SystemExit(f'No hay una corrida válida para usar como start: {start}. Ejecute primero la heurística.')

    if (args.modelo == 'lns' or (args.modelo == 'ambos' and not args.sin_lns)) and not args.estimar:
        horas = args.horas_lns if args.horas_lns is not None else args.tiempo_exacto / 3600
        _ejecutar([py, os.path.join(COMUN, 'busqueda_por_avion.py'),
                   '--corrida', start,
                   '--salida', os.path.join(resultados, 'lns'),
                   '--modelo', 'continuo', '--exacto', '--borde', 'flexible', '--smax', s_max,
                   '--vecindario', args.vecindario_lns,
                   '--ventana-h', str(args.ventana_h), '--ventana-paso', str(args.ventana_paso),
                   '--ventana-rango', f'0-{H:g}',
                   '--tiempo', str(args.tiempo_lns), '--norel', str(args.norel_lns),
                   '--vueltas', str(args.vueltas_lns), '--horas', f'{horas:g}'],
                  env, f'[3/4] LNS (búsqueda por vecindarios) desde la solución inicial ({D} días)')

    if args.modelo == 'sin_transbordos' and not args.estimar:   # ya no corre con 'ambos': no se usa en la comparación
        cmd = [py, os.path.join(COMUN, 'warm_start_milp.py'),
               '--corrida', start,
               '--salida', os.path.join(resultados, 'milp_sin_transbordos'),
               '--tiempo', str(args.tiempo_milp),
               '--smax', s_max, '--gap', '0.01', '--mipfocus', '1',
               '--norel', str(args.norel)]
        if args.solo_verificar:
            cmd.append('--solo-verificar')
        _ejecutar(cmd, env, f'[extra] MILP integrado sin transbordos internos ({D} días)')

    if args.modelo in ('cota', 'ambos'):
        # la cota no depende del start, pero el gap se informa contra la mejor solución disponible: la del LNS si existe
        lns = os.path.join(resultados, 'lns')
        ref = lns if os.path.exists(os.path.join(lns, 'indicadores_kpi.json')) else start
        cmd = [py, os.path.join(COMUN, 'modelo_integrado_espacio_tiempo.py'),
               '--corrida', ref,
               '--salida', os.path.join(resultados, f'cota_optimista_dt{args.dt_cota:g}'),
               '--libres', 'todos', '--optimista', '--interchange', '--enlace-fuerte',
               '--dt', f'{args.dt_cota:g}',
               '--tiempo', f'{args.tiempo_cota if args.tiempo_cota is not None else args.tiempo_exacto:g}']
        if args.relajacion_cota:
            cmd.append('--relajacion')
        if args.estimar:
            cmd.append('--estimar')
        _ejecutar(cmd, env, f'[4/4] Cota optimista: red espacio-tiempo optimista de {args.dt_cota * 60:g} min ({D} días)')

    if args.modelo == 'exacto':
        cmd = [py, os.path.join(COMUN, 'milp_continuo_transbordos.py'),
               '--corrida', start,
               '--salida', os.path.join(resultados, 'milp_exacto'),
               '--libres', 'todos', '--smax', s_max, '--exacto', '--forzar',
               '--borde', 'flexible',
               '--tiempo', str(args.tiempo_exacto),
               '--norel', str(args.norel), '--gap', '0.01', '--mipfocus', '1']
        if args.estimar:
            cmd.append('--estimar')
        _ejecutar(cmd, env, f'[extra] MILP exacto con transbordos e interchanges ({D} días)')

    print(f'\nListo. Resultados en {resultados}')


def main():
    correr(3)


if __name__ == '__main__':
    main()
