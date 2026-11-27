# Sensibilidad de cambios de operador

Este directorio reúne dos análisis complementarios. Comparten la misma solución semanal de referencia, pero usan
protocolos distintos; por eso sus resultados no deben concatenarse como si provinieran de una sola batería.

## 1. Barrido con vuelos y carga fijos

El script `sensibilidad_operadores.py` conserva el itinerario y la carga de la solución de referencia y resuelve un
MILP de asignación de filiales. Evalúa:

- máximos de 40, 30, 20, 10 y 0 cambios;
- permanencia mínima de 50 % y 80 % con el operador base;
- bandas de horas por operador de ±50 % y ±30 %;
- costos explícitos por cambio;
- pérdida de derechos de tráfico y prohibición de cambios en MIA.

Archivos principales:

- `resumen_operadores.csv`: resultados completos;
- `tabla_operadores.tex`: tabla lista para el informe;
- `margen_limites_operador.png`: comparación gráfica.

Las filas cuyo campo `solver` indica `Time limit reached` son soluciones factibles, pero no óptimos certificados.
Por lo tanto, se interpretan como cotas inferiores para el margen con los vuelos y la carga fijados.

## 2. Reoptimización de carga con vuelos fijos

El comando `python ejecutar_sensibilidad.py --grupo operadores` mantiene los vuelos de la referencia, pero alterna
la asignación exacta de operadores con la reoptimización de la carga. Cada resultado se verifica con
`src/validador.py`. Este protocolo incorpora además:

- permanencia mínima de 40 %, 50 %, 80 % y 100 % por avión;
- políticas combinadas de máximo 20 cambios con 40 % u 80 % de permanencia;
- una corrida LNS que vuelve a optimizar los vuelos para la política 20 cambios + 80 %.

Los resultados consolidados y gráficos están en `reoptimizacion_carga/`. Las corridas completas se conservan en
`data/results/sensibilidad/operadores_*` y la figura vectorial para LaTeX está en
`docs/figuras/sensibilidad_operadores_tradeoff.pdf`.

## Comparabilidad

`comparacion_protocolos.csv` contrasta únicamente los seis escenarios equivalentes. Los márgenes difieren menos de
0,07 % en todos ellos, lo que muestra que la conclusión general es robusta: limitar cambios y exigir permanencia con
el operador oficial reduce la concentración en PAC a cambio de margen. Las pequeñas diferencias se explican por la
reoptimización de carga, el desempate entre asignaciones y, en el escenario 20 cambios + 80 %, por el límite de tiempo
del MILP con carga fija.

Para el informe conviene usar el barrido con carga fija para mostrar amplitud de extensiones y el protocolo con carga
reoptimizada para justificar en detalle las políticas 40 %, 20+40 y la adaptación de la red.
