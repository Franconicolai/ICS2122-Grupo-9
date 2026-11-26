"""Genera las instancias de 2 y 3 días usadas por las pruebas del MILP integrado.

Lee la semana completa de ``data/raw data`` y escribe dos carpetas nuevas:

* ``pruebas_milp/2_dias/data/raw``  -> miércoles y jueves originales (días 3-4), H = 48 h;
* ``pruebas_milp/3_dias/data/raw``  -> miércoles, jueves y viernes originales (días 3-5), H = 72 h.

Decisiones de modelado (idénticas para la heurística y para el MILP, porque ambas leen el mismo RAW):

1. La demanda diaria de esos días se recola en las primeras columnas ``mon, tue, ...``; los días que no se
   usan quedan en cero. Así ``int(t // 24)`` sigue numerando los días desde 0 sin tocar el código.
2. Las frecuencias mínimas se escalan de 7 días al horizonte con ``ceil(f * D / 7)`` (nunca por debajo de 1
   si había frecuencia en la semana completa).
3. La flota completa se conserva. Como no existe ventana de 2 o 3 días que contenga los 19 mantenimientos,
   cada ventana se reubica dentro del horizonte conservando su duración. Las que ya caían en los días
   elegidos solo se desplazan ``48 h`` hacia atrás; el resto se envuelve con módulo ``H`` y se recorta si hace
   falta. Esto mantiene la regla de mantenimiento del validador sin reducir la flota ni reescalar demanda.
4. ``week_start`` pasa a ser el primer día de la ventana (2026-03-04) y los horarios de mantenimiento se
   expresan relativos a ese instante.

Las frecuencias que no caben en el horizonte se revisan después con ``verificar_frecuencias.py``. OJO: regenerar
una instancia deshace sus ajustes manuales (2 y 1 días tienen frecuencias quitadas a mano; ver su INSTANCIA.md).

Uso:
    python pruebas_milp/comun/generar_datos_prueba.py        # 2 y 3 días
    python pruebas_milp/comun/generar_datos_prueba.py 1      # solo la de 1 día
"""
import argparse
import csv
import json
import math
import os
from datetime import datetime, timedelta

COMUN = os.path.dirname(os.path.abspath(__file__))
PRUEBAS = os.path.dirname(COMUN)
RAIZ = os.path.dirname(PRUEBAS)
ORIGINAL = os.path.join(RAIZ, 'data', 'raw data')

DIAS_SEMANA = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
# Valores de data/raw data/ops_rules.yaml (se copian aquí para no depender de PyYAML al generar).
TECNICOS = {'PTY', 'SID'}
TAT = {'default': 70 / 60, 'technical_stop': 50 / 60}
MAX_BLOQUE_H = 9.0
CONFIG = {
    1: {'dias': [3], 'nombres': ['wed'], 'inicio': '2026-03-04'},
    2: {'dias': [3, 4], 'nombres': ['wed', 'thu'], 'inicio': '2026-03-04'},
    3: {'dias': [3, 4, 5], 'nombres': ['wed', 'thu', 'fri'], 'inicio': '2026-03-04'},
}
ARCHIVOS_COPIA = [
    'airports.csv', 'cost_params.csv', 'fleet.csv', 'interchange_airports.csv',
    'legs_catalog.csv', 'landing_fees.csv', 'traffic_rights.csv',
]


def leer_csv(nombre):
    with open(os.path.join(ORIGINAL, nombre), encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh))


def escribir_csv(ruta, columnas, filas):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=columnas)
        w.writeheader()
        w.writerows(filas)


def generar_demanda(dias_originales):
    filas = leer_csv('demand_daily.csv')
    salida = []
    for r in filas:
        nueva = {'origin': r['origin'], 'dest': r['dest']}
        for i, col in enumerate(DIAS_SEMANA):
            nueva[col] = f'{float(r[DIAS_SEMANA[dias_originales[i] - 1]]):.6f}' if i < len(dias_originales) else '0.0'
        salida.append(nueva)
    return ['origin', 'dest'] + DIAS_SEMANA, salida


def generar_demanda_semanal(dias_originales, H):
    diario = {(r['origin'], r['dest']): r for r in leer_csv('demand_daily.csv')}
    filas = leer_csv('demand_weekly.csv')
    salida = []
    for r in filas:
        par = (r['origin'], r['dest'])
        tons = sum(float(diario.get(par, {}).get(DIAS_SEMANA[d - 1], 0.0)) for d in dias_originales)
        f = int(float(r['min_weekly_freq']))
        nueva = dict(r)
        nueva['tons_week'] = f'{tons:.6f}'
        nueva['min_weekly_freq'] = str(math.ceil(f * H / 168.0) if f > 0 else 0)
        salida.append(nueva)
    columnas = list(filas[0].keys()) if filas else []
    return columnas, salida


def generar_mantenimiento(inicio_original, inicio_nuevo, H):
    ini = datetime.fromisoformat(inicio_original)
    nuevo_ini = datetime.fromisoformat(inicio_nuevo)
    filas = leer_csv('maintenance.csv')
    salida = []
    for r in filas:
        h0 = (datetime.fromisoformat(r['start_datetime']) - ini).total_seconds() / 3600.0
        h1 = (datetime.fromisoformat(r['end_datetime']) - ini).total_seconds() / 3600.0
        dur = h1 - h0
        if 48.0 <= h0 and h1 <= 48.0 + H + 1e-9:
            nh0 = h0 - 48.0                       # ya cae en los días elegidos
        else:
            nh0 = (h0 - 48.0) % H                 # se envuelve al horizonte reducido
        if dur > H - 1.0:                         # protección: ninguna ventana cabe en H
            dur = H - 1.0
        if nh0 + dur > H:
            nh0 = max(0.0, H - dur - 0.5)
        nh1 = nh0 + dur
        salida.append({
            'aircraft_id': r['aircraft_id'],
            'airport': r['airport'],
            'start_datetime': (nuevo_ini + timedelta(hours=nh0)).replace(microsecond=0).isoformat(),
            'end_datetime': (nuevo_ini + timedelta(hours=nh1)).replace(microsecond=0).isoformat(),
        })
    return ['aircraft_id', 'airport', 'start_datetime', 'end_datetime'], salida


def generar_ops_rules(inicio_nuevo, D, H, nombres):
    with open(os.path.join(ORIGINAL, 'ops_rules.yaml'), encoding='utf-8', errors='replace') as fh:
        texto = fh.read()
    viejo = "week_start: '2026-03-02'"
    if texto.count(viejo) != 1:
        raise RuntimeError('No se encontró week_start en ops_rules.yaml')
    texto = texto.replace(viejo, f"week_start: '{inicio_nuevo}'")
    texto += (
        '\n# --- Instancia de prueba generada por pruebas_milp/comun/generar_datos_prueba.py ---\n'
        f'horizonte_dias: {D}\n'
        f'horizonte_horas: {H}\n'
        f'dias_originales: [{", ".join(nombres)}]\n'
    )
    return texto


def s_max_seguro(H):
    """Cota superior válida de posiciones por avión para el MILP continuo.

    Usa el ciclo mínimo (bloque + TAT) de cualquier tramo que pueda volar alguna filial. Es más floja que
    ``cota_posiciones`` (no descuenta mantenimiento), pero garantiza que cualquier solución de la grilla de la
    heurística quepa como MIP start, incluso si un avión llega a usar todos los bloques del horizonte.
    """
    ap = {r['iata']: r['country'] for r in leer_csv('airports.csv')}
    tr = leer_csv('traffic_rights.csv')
    permitido = {(r['operator'], r['country']) for r in tr if r['allowed'] == '1'}
    operadores = sorted({r['operator'] for r in tr})
    tau = {(r['origin'], r['dest']): float(r['block_hours']) for r in leer_csv('legs_catalog.csv')}
    factibles = [e for e in tau if tau[e] <= MAX_BLOQUE_H and any(
        (o, ap[e[0]]) in permitido and (o, ap[e[1]]) in permitido for o in operadores)]
    ciclo = min(tau[e] + (TAT['technical_stop'] if e[1] in TECNICOS else TAT['default']) for e in factibles)
    return math.ceil(H / ciclo) + 1


def generar(D, cfg):
    H = 24 * D
    destino = os.path.join(PRUEBAS, f'{D}_dias', 'data', 'raw')
    os.makedirs(destino, exist_ok=True)
    for nombre in ARCHIVOS_COPIA:
        with open(os.path.join(ORIGINAL, nombre), encoding='utf-8', errors='replace') as fh:
            texto = fh.read()
        with open(os.path.join(destino, nombre), 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(texto)

    columnas, filas = generar_demanda(cfg['dias'])
    escribir_csv(os.path.join(destino, 'demand_daily.csv'), columnas, filas)
    columnas, filas = generar_demanda_semanal(cfg['dias'], H)
    escribir_csv(os.path.join(destino, 'demand_weekly.csv'), columnas, filas)
    columnas, filas = generar_mantenimiento('2026-03-02', cfg['inicio'], H)
    escribir_csv(os.path.join(destino, 'maintenance.csv'), columnas, filas)
    with open(os.path.join(destino, 'ops_rules.yaml'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(generar_ops_rules(cfg['inicio'], D, H, cfg['nombres']))

    with open(os.path.join(destino, 'config_prueba.json'), 'w', encoding='utf-8', newline='\n') as fh:
        json.dump({
            'dias': D,
            'horas': H,
            'inicio': cfg['inicio'],
            'dias_originales': cfg['nombres'],
            's_max_seguro': s_max_seguro(H),
        }, fh, indent=2, ensure_ascii=False)

    with open(os.path.join(destino, 'INSTANCIA.md'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(
            f'# Instancia de {D} días\n\n'
            f'- Horizonte: **{H} h**, desde `{cfg["inicio"]}` 00:00 UTC.\n'
            f'- Días originales: **{", ".join(cfg["nombres"])}** (días {cfg["dias"][0]}-{cfg["dias"][-1]} de la semana).\n'
            f'- Flota: los 19 aviones de la rama; sus ventanas de mantenimiento se reubicaron dentro del horizonte '
            f'conservando la duración original.\n'
            f'- Demanda: solo esos días, recolocada en `mon..{DIAS_SEMANA[D-1]}`; el resto de columnas es cero.\n'
            f'- Frecuencias: `ceil(f_semanal * {D} / 7)`.\n'
            f'- `s_max_seguro` (en `config_prueba.json`): cota superior válida de posiciones por avión para el MILP; '
            f'se usa en vez de `cota` para que el MIP start de la heurística nunca sea rechazado por tener más vuelos '
            f'que posiciones.\n'
            f'- Generada por `pruebas_milp/comun/generar_datos_prueba.py`.\n'
        )
    print(f'lista: {destino}')


def main():
    ap = argparse.ArgumentParser(description='Genera las instancias de horizonte reducido.')
    ap.add_argument('dias', type=int, nargs='*', default=[2, 3], choices=sorted(CONFIG),
                    help='instancias a generar (por defecto 2 y 3)')
    for D in ap.parse_args().dias:
        generar(D, CONFIG[D])


if __name__ == '__main__':
    main()
