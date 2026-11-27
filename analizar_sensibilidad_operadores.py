"""Genera tablas, gráficos y conclusiones de la sensibilidad de cambios de operador."""
import json
import os
from pathlib import Path

os.environ.setdefault('MPLCONFIGDIR', '/private/tmp/capstone-matplotlib')

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter


RAIZ = Path('data/results/sensibilidad')
ENTRADA = RAIZ / 'resumen.csv'
SALIDA = Path('data/results/sensibilidad_operadores/reoptimizacion_carga')
REOPT = RAIZ / 'operadores_max20_base80_reopt' / 'indicadores_kpi.json'
OPS = ('PAC', 'BRA', 'SUR', 'AND')
COLORES = {'PAC': '#2F6B9A', 'BRA': '#2A9D8F', 'SUR': '#E9C46A', 'AND': '#B23A48'}

ESCENARIOS = [
    ('base', 'Sin restricciones', 'Referencia'),
    ('operadores_max20', 'Máximo 20 cambios', 'Límite de cambios'),
    ('operadores_max10', 'Máximo 10 cambios', 'Límite de cambios'),
    ('operadores_base40', 'Mínimo 40% oficial', 'Permanencia oficial'),
    ('operadores_base50', 'Mínimo 50% oficial', 'Permanencia oficial'),
    ('operadores_base80', 'Mínimo 80% oficial', 'Permanencia oficial'),
    ('operadores_base100', '100% oficial', 'Sin interchanges'),
    ('operadores_max20_base40', 'Máximo 20 + 40% oficial', 'Política combinada'),
    ('operadores_max20_base80', 'Máximo 20 + 80% oficial', 'Política combinada'),
]


def usd_millones(x, _pos=None):
    return f'USD {x / 1e6:.1f} M'


def entero_es(x):
    return f'{int(round(x)):,}'.replace(',', '.')


def cargar():
    df = pd.read_csv(ENTRADA)
    if df.etiqueta.duplicated().any():
        raise ValueError('resumen.csv contiene etiquetas duplicadas')
    meta = pd.DataFrame(ESCENARIOS, columns=['etiqueta', 'politica', 'familia'])
    faltan = sorted(set(meta.etiqueta) - set(df.etiqueta))
    if faltan:
        raise ValueError(f'faltan resultados de operadores: {faltan}')
    tabla = meta.merge(df, on='etiqueta', how='left', validate='one_to_one')
    margen_base = float(tabla.loc[tabla.etiqueta == 'base', 'margen_usd'].iloc[0])
    tabla['perdida_usd'] = margen_base - tabla.margen_usd
    tabla['perdida_pct'] = 100 * tabla.perdida_usd / margen_base
    return tabla, margen_base


def kpis(etiqueta):
    ruta = RAIZ / etiqueta / 'indicadores_kpi.json'
    with ruta.open(encoding='utf-8') as f:
        return json.load(f)['kpis']


def grafico_cambios(tabla, margen_base):
    por = tabla.set_index('etiqueta')
    etiquetas = ['operadores_base100', 'operadores_max10', 'operadores_max20', 'base']
    x = [por.loc[e, 'interchanges'] for e in etiquetas]
    y = [por.loc[e, 'margen_usd'] for e in etiquetas]
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    ax.plot(x, y, marker='o', lw=2.5, color='#2F6B9A')
    for xx, yy in zip(x, y):
        ax.annotate(f'USD {yy / 1e6:.2f} M', (xx, yy), xytext=(0, 9), textcoords='offset points', ha='center')
    ax.axhline(margen_base, color='#222222', ls='--', lw=1.1, alpha=.7)
    ax.set_xlabel('Cambios de operador durante la semana')
    ax.set_ylabel('Margen semanal validado')
    ax.yaxis.set_major_formatter(FuncFormatter(usd_millones))
    ax.set_title('Acotar los cambios conserva parte del valor de los interchanges', weight='bold')
    ax.grid(alpha=.22)
    fig.tight_layout()
    fig.savefig(SALIDA / 'margen_vs_cambios.png', dpi=240)
    plt.close(fig)


def grafico_permanencia(tabla):
    por = tabla.set_index('etiqueta')
    etiquetas = ['base', 'operadores_base40', 'operadores_base50', 'operadores_base80', 'operadores_base100']
    x = [0, 40, 50, 80, 100]
    margen = [por.loc[e, 'margen_usd'] for e in etiquetas]
    pac = [por.loc[e, 'pct_horas_pac'] for e in etiquetas]
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    ax2 = ax.twinx()
    l1 = ax.plot(x, margen, marker='o', lw=2.5, color='#2F6B9A', label='Margen')
    l2 = ax2.plot(x, pac, marker='s', lw=2.2, color='#E07A2D', label='Horas operadas por PAC')
    ax.set_xticks(x, ['Sin mínimo', '40%', '50%', '80%', '100%'])
    ax.set_xlabel('Permanencia mínima de cada avión con su operador oficial')
    ax.set_ylabel('Margen semanal validado')
    ax2.set_ylabel('Participación de PAC en horas bloque (%)')
    ax.yaxis.set_major_formatter(FuncFormatter(usd_millones))
    ax.grid(alpha=.22)
    ax.legend(l1 + l2, [x.get_label() for x in l1 + l2], loc='center left')
    ax.set_title('Exigir permanencia con la filial oficial reduce la concentración en PAC', weight='bold')
    fig.tight_layout()
    fig.savefig(SALIDA / 'margen_y_pac_vs_permanencia.png', dpi=240)
    plt.close(fig)


def grafico_mix_operadores():
    etiquetas = ['base', 'operadores_max20', 'operadores_max10', 'operadores_base40', 'operadores_base80',
                 'operadores_max20_base40', 'operadores_max20_base80', 'operadores_base100']
    nombres = ['Irrestricto', 'Máx. 20', 'Máx. 10', '40% oficial', '80% oficial',
               '20 + 40%', '20 + 80%', '100% oficial']
    datos = []
    for etiqueta in etiquetas:
        por_op = kpis(etiqueta).get('horas_por_operador', {})
        total = sum(por_op.values())
        datos.append({o: 100 * por_op.get(o, 0.0) / total if total else 0.0 for o in OPS})
    df = pd.DataFrame(datos, index=nombres)
    fig, ax = plt.subplots(figsize=(9.5, 5.6))
    izquierda = pd.Series(0.0, index=df.index)
    for op in OPS:
        ax.barh(df.index, df[op], left=izquierda, label=op, color=COLORES[op])
        izquierda += df[op]
    ax.set_xlim(0, 100)
    ax.set_xlabel('Participación en las horas bloque (%)')
    ax.set_title('Las políticas realistas reparten la operación entre las cuatro filiales', weight='bold')
    ax.legend(ncol=4, loc='lower center', bbox_to_anchor=(.5, -0.24))
    ax.grid(axis='x', alpha=.2)
    fig.tight_layout()
    fig.savefig(SALIDA / 'mix_horas_por_operador.png', dpi=240)
    plt.close(fig)


def cargar_reopt():
    if not REOPT.exists():
        return None
    with REOPT.open(encoding='utf-8') as f:
        datos = json.load(f)
    return datos['kpis'] if datos.get('validador_ok') else None


def grafico_reopt(tabla, reopt):
    fijo = float(tabla.loc[tabla.etiqueta == 'operadores_max20_base80', 'margen_usd'].iloc[0])
    valores = [fijo, reopt['margen_usd']]
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    barras = ax.bar(['Vuelos fijos', 'Vuelos reoptimizados'], valores, color=['#7A9EBD', '#2A9D8F'], width=.58)
    ax.bar_label(barras, labels=[f'USD {x / 1e6:.3f} M' for x in valores], padding=5)
    ax.set_ylabel('Margen semanal validado')
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _pos: f'USD {x / 1e6:.3f} M'))
    ax.set_title('Efecto de reoptimizar los vuelos bajo la política combinada', weight='bold')
    ax.grid(axis='y', alpha=.2)
    diferencia = max(valores) - min(valores)
    margen = max(1_000, diferencia * .35)
    ax.set_ylim(min(valores) - margen, max(valores) + 1.5 * margen)
    ax.text(.5, .93, f'+USD {entero_es(diferencia)}', transform=ax.transAxes, ha='center', va='top',
            color='#1F6F65', weight='bold')
    fig.tight_layout()
    fig.savefig(SALIDA / 'politica_combinada_fijo_vs_reoptimizado.png', dpi=240)
    plt.close(fig)


def escribir_resumen(tabla, margen_base, reopt=None):
    por = tabla.set_index('etiqueta')
    combinado = por.loc['operadores_max20_base80']
    combinado40 = por.loc['operadores_max20_base40']
    max20 = por.loc['operadores_max20']
    base40 = por.loc['operadores_base40']
    base80 = por.loc['operadores_base80']
    sin = por.loc['operadores_base100']
    lineas = [
        '# Sensibilidad de las restricciones a los cambios de operador', '',
        '## Alcance', '',
        'Se mantienen fijos los vuelos y horarios de la solución de referencia. En cada escenario se optimizan '
        'exactamente las filiales operadoras para la carga vigente y luego se reoptimiza la carga; el validador '
        'independiente comprueba tanto las reglas originales como la nueva política.', '',
        'El límite de cambios es global para la semana. La permanencia se mide por horas bloque y se exige por avión, '
        'no como promedio de flota.', '',
        '## Resultados', '',
        '| Política | Margen (USD) | Pérdida | Cambios | PAC horas | Horas oficiales | Mínimo por avión | Demanda |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for r in tabla.itertuples():
        lineas.append(f'| {r.politica} | {entero_es(r.margen_usd)} | {r.perdida_pct:.2f}% | '
                      f'{int(r.interchanges)} | {r.pct_horas_pac:.2f}% | {r.pct_horas_operador_base:.2f}% | '
                      f'{r.min_pct_horas_operador_base:.2f}% | {r.pct_demanda:.2f}% |')
    lineas += [
        '', '## Lectura', '',
        f'- La solución irrestricta obtiene USD {entero_es(margen_base)} y concentra '
        f'{por.loc["base", "pct_horas_pac"]:.2f}% de las horas en PAC.',
        f'- Un máximo de 20 cambios conserva USD {entero_es(max20.margen_usd)} '
        f'({max20.perdida_pct:.2f}% menos que la referencia) y reduce PAC a {max20.pct_horas_pac:.2f}% de las horas.',
        f'- Exigir 40% oficial por avión entrega USD {entero_es(base40.margen_usd)} '
        f'({base40.perdida_pct:.2f}% menos que la referencia), con {int(base40.interchanges)} cambios y '
        f'{base40.pct_horas_pac:.2f}% de las horas operadas por PAC. La regla aislada no limita las transiciones: '
        f'son {int(base40.interchanges - por.loc["base", "interchanges"])} cambios más que en el caso irrestricto.',
        f'- Al combinar 40% oficial con un máximo de 20 cambios, el margen es USD '
        f'{entero_es(combinado40.margen_usd)} ({combinado40.perdida_pct:.2f}% menos que la referencia), '
        f'con {combinado40.pct_horas_pac:.2f}% de las horas en PAC. Frente al 40% aislado, elimina '
        f'{int(base40.interchanges - combinado40.interchanges)} cambios a un costo de USD '
        f'{entero_es(base40.margen_usd - combinado40.margen_usd)} por semana.',
        f'- Frente a usar solamente el máximo de 20 cambios, añadir la garantía de 40% por avión cuesta USD '
        f'{entero_es(max20.margen_usd - combinado40.margen_usd)} y evita que algún avión quede completamente '
        'fuera de su operador oficial.',
        f'- Exigir 80% oficial por avión deja un margen de USD {entero_es(base80.margen_usd)}, pero por sí solo '
        f'puede requerir {int(base80.interchanges)} cambios; por eso no reemplaza el límite global.',
        f'- La política combinada (20 cambios y 80% oficial) logra USD {entero_es(combinado.margen_usd)}, '
        f'con una pérdida de {combinado.perdida_pct:.2f}% y {combinado.pct_horas_pac:.2f}% de las horas en PAC.',
        f'- Prohibir completamente los interchanges deja USD {entero_es(sin.margen_usd)}. La diferencia entre esa '
        f'solución y la política combinada es USD {entero_es(combinado.margen_usd - sin.margen_usd)}, que cuantifica '
        'el valor de conservar interchanges acotados.', '',
        'Estos valores corresponden al protocolo de vuelos fijos. La reoptimización de vuelos del escenario combinado '
        'se reporta por separado para medir cuánto se recupera al adaptar la red.',
    ]
    if reopt is not None:
        ganancia = reopt['margen_usd'] - combinado.margen_usd
        signo = '+' if ganancia >= 0 else '-'
        lineas += ['', '## Reoptimización de la política combinada', '',
                   f'La búsqueda por vecindarios entrega un margen validado de USD {entero_es(reopt["margen_usd"])} '
                   f'({signo}USD {entero_es(abs(ganancia))} frente a los vuelos fijos), '
                   f'con {int(reopt["interchanges"])} cambios, '
                   f'{reopt["min_pct_horas_operador_base"]:.2f}% como mínimo por avión y '
                   f'{reopt["pct_demanda"]:.2f}% de demanda atendida.']
    (SALIDA / 'resumen_operadores.md').write_text('\n'.join(lineas) + '\n', encoding='utf-8')


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    tabla, margen_base = cargar()
    columnas = ['politica', 'familia', 'etiqueta', 'margen_usd', 'perdida_usd', 'perdida_pct', 'pct_demanda',
                'interchanges', 'max_interchanges', 'min_share_base_pct', 'pct_horas_pac',
                'pct_horas_operador_base', 'min_pct_horas_operador_base', 'vuelos_vacios', 'aviones_usados',
                'factor_ocupacion_pct']
    tabla[columnas].to_csv(SALIDA / 'tabla_operadores.csv', index=False)
    grafico_cambios(tabla, margen_base)
    grafico_permanencia(tabla)
    grafico_mix_operadores()
    reopt = cargar_reopt()
    if reopt is not None:
        pd.DataFrame([{'protocolo': 'Vuelos fijos',
                       'margen_usd': float(tabla.loc[tabla.etiqueta == 'operadores_max20_base80', 'margen_usd'].iloc[0])},
                      {'protocolo': 'Vuelos reoptimizados', 'margen_usd': reopt['margen_usd']}]).to_csv(
            SALIDA / 'comparacion_reoptimizacion.csv', index=False)
        grafico_reopt(tabla, reopt)
    escribir_resumen(tabla, margen_base, reopt)
    print(f'Análisis de operadores generado en {SALIDA}: {len(tabla)} escenarios validados')


if __name__ == '__main__':
    main()
