"""Copia el código de la rama a ``pruebas_milp/comun`` y adapta sólo el horizonte.

No modifica los archivos originales: lee desde la raíz del repositorio y escribe copias nuevas en esta carpeta.
Los cambios son mínimos y están limitados a sustituir los literales ``168`` / ``range(1, 8)`` por el horizonte
de la prueba, leído de las variables de entorno ``DIAS_PRUEBA`` y ``H_PRUEBA``.

Uso:
    python pruebas_milp/comun/preparar_codigo.py
"""
import os
import shutil

COMUN = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(COMUN))

# (archivo de origen, archivo de destino, lista de (texto original, texto nuevo))
ADAPTACIONES = [
    (
        'gurobi_model.py', 'gurobi_model.py',
        [(
            "H = 168.0             # horas de la semana (lunes 00:00 a domingo 24:00, UTC)\n"
            "DIAS = range(1, 8)    # día de salida del vuelo: 1 = lunes ... 7 = domingo",
            "DIAS_PRUEBA = int(os.environ.get('DIAS_PRUEBA', '7'))\n"
            "H = float(os.environ.get('H_PRUEBA', 24.0 * DIAS_PRUEBA))  # horas del horizonte de la prueba\n"
            "DIAS = range(1, DIAS_PRUEBA + 1)  # día de salida: 1 = primer día de la prueba",
        )],
    ),
    (
        os.path.join('src', 'red_espacio_tiempo.py'), os.path.join('src', 'red_espacio_tiempo.py'),
        [(
            "H = 168.0",
            "DIAS_PRUEBA = int(os.environ.get('DIAS_PRUEBA', '7'))\n"
            "H = float(os.environ.get('H_PRUEBA', 24.0 * DIAS_PRUEBA))",
        )],
    ),
    (
        os.path.join('src', 'validador.py'), os.path.join('src', 'validador.py'),
        [(
            "    H = 168.0",
            "    DIAS_PRUEBA = int(os.environ.get('DIAS_PRUEBA', '7'))\n"
            "    H = float(os.environ.get('H_PRUEBA', 24.0 * DIAS_PRUEBA))",
        )],
    ),
    (
        os.path.join('src', 'asignacion_carga_multitramos.py'),
        os.path.join('src', 'asignacion_carga_multitramos.py'),
        [
            (
                'TTR_H = float(os.environ.get("TTR_H", 2.0))',
                'TTR_H = float(os.environ.get("TTR_H", 2.0))\n'
                'DIAS_PRUEBA = int(os.environ.get("DIAS_PRUEBA", "7"))\n'
                'H_PRUEBA = float(os.environ.get("H_PRUEBA", 24.0 * DIAS_PRUEBA))',
            ),
            (
                "gap_ciclico = float(primero[\"t_dep\"]) + 168.0 - float(ultimo[\"t_arr\"])",
                "gap_ciclico = float(primero[\"t_dep\"]) + H_PRUEBA - float(ultimo[\"t_arr\"])",
            ),
        ],
    ),
    (
        'modelo_integrado_espacio_tiempo.py', 'modelo_integrado_espacio_tiempo.py',
        [(
            "raise ValueError('DT debe dividir las 168 h de la semana')",
            "raise ValueError(f'DT debe dividir las {gm.H:g} h del horizonte de la prueba')",
        )],
    ),
]

# Copias textuales sin cambios (se mantienen aquí para que la carpeta sea reproducible).
COPIAS = [
    'correr_heuristica.py',
    'busqueda_por_avion.py',          # LNS, para compararlo con el MILP exacto en el mismo horizonte
    'warm_start_milp.py',
    'milp_continuo_transbordos.py',
    'reasignar_operadores.py',
    'main.py',
    os.path.join('src', 'reoptimizacion_por_avion.py'),
    os.path.join('src', 'asignar_operadores.py'),
    os.path.join('src', 'solver_util.py'),
]


def _leer(ruta):
    with open(ruta, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def _escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(texto)


def main():
    os.makedirs(os.path.join(COMUN, 'src'), exist_ok=True)
    for origen, destino, reemplazos in ADAPTACIONES:
        texto = _leer(os.path.join(RAIZ, origen))
        for viejo, nuevo in reemplazos:
            if texto.count(viejo) != 1:
                raise RuntimeError(f'{origen}: esperaba 1 aparición de {viejo!r}, hay {texto.count(viejo)}')
            texto = texto.replace(viejo, nuevo)
        _escribir(os.path.join(COMUN, destino), texto)
        print(f'adaptado: {destino}')
    for nombre in COPIAS:
        shutil.copyfile(os.path.join(RAIZ, nombre), os.path.join(COMUN, nombre))
        print(f'copiado:  {nombre}')
    init = os.path.join(COMUN, 'src', '__init__.py')
    if not os.path.exists(init):
        _escribir(init, '"""Paquete local adaptado para las pruebas de horizonte reducido."""\n')
    print(f'\nCódigo listo en {COMUN}')


if __name__ == '__main__':
    main()
