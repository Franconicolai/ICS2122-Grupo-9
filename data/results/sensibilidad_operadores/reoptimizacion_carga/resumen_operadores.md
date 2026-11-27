# Sensibilidad de las restricciones a los cambios de operador

## Alcance

Se mantienen fijos los vuelos y horarios de la solución de referencia. En cada escenario se optimizan exactamente las filiales operadoras para la carga vigente y luego se reoptimiza la carga; el validador independiente comprueba tanto las reglas originales como la nueva política.

El límite de cambios es global para la semana. La permanencia se mide por horas bloque y se exige por avión, no como promedio de flota.

## Resultados

| Política | Margen (USD) | Pérdida | Cambios | PAC horas | Horas oficiales | Mínimo por avión | Demanda |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sin restricciones | 7.520.006 | 0.00% | 53 | 92.59% | 20.77% | 0.00% | 95.76% |
| Máximo 20 cambios | 7.241.929 | 3.70% | 20 | 72.40% | 43.30% | 0.00% | 95.76% |
| Máximo 10 cambios | 6.889.570 | 8.38% | 10 | 48.80% | 66.89% | 0.00% | 95.76% |
| Mínimo 40% oficial | 7.113.943 | 5.40% | 174 | 66.18% | 49.52% | 40.00% | 95.76% |
| Mínimo 50% oficial | 6.996.277 | 6.96% | 214 | 57.67% | 58.02% | 50.00% | 95.76% |
| Mínimo 80% oficial | 6.633.286 | 11.79% | 106 | 32.43% | 83.27% | 80.00% | 95.76% |
| 100% oficial | 6.388.786 | 15.04% | 0 | 15.70% | 100.00% | 100.00% | 95.75% |
| Máximo 20 + 40% oficial | 6.946.565 | 7.63% | 20 | 52.62% | 63.07% | 40.03% | 95.76% |
| Máximo 20 + 80% oficial | 6.576.365 | 12.55% | 20 | 28.02% | 87.68% | 80.02% | 95.76% |

## Lectura

- La solución irrestricta obtiene USD 7.520.006 y concentra 92.59% de las horas en PAC.
- Un máximo de 20 cambios conserva USD 7.241.929 (3.70% menos que la referencia) y reduce PAC a 72.40% de las horas.
- Exigir 40% oficial por avión entrega USD 7.113.943 (5.40% menos que la referencia), con 174 cambios y 66.18% de las horas operadas por PAC. La regla aislada no limita las transiciones: son 121 cambios más que en el caso irrestricto.
- Al combinar 40% oficial con un máximo de 20 cambios, el margen es USD 6.946.565 (7.63% menos que la referencia), con 52.62% de las horas en PAC. Frente al 40% aislado, elimina 154 cambios a un costo de USD 167.378 por semana.
- Frente a usar solamente el máximo de 20 cambios, añadir la garantía de 40% por avión cuesta USD 295.364 y evita que algún avión quede completamente fuera de su operador oficial.
- Exigir 80% oficial por avión deja un margen de USD 6.633.286, pero por sí solo puede requerir 106 cambios; por eso no reemplaza el límite global.
- La política combinada (20 cambios y 80% oficial) logra USD 6.576.365, con una pérdida de 12.55% y 28.02% de las horas en PAC.
- Prohibir completamente los interchanges deja USD 6.388.786. La diferencia entre esa solución y la política combinada es USD 187.579, que cuantifica el valor de conservar interchanges acotados.

Estos valores corresponden al protocolo de vuelos fijos. La reoptimización de vuelos del escenario combinado se reporta por separado para medir cuánto se recupera al adaptar la red.

## Reoptimización de la política combinada

La búsqueda por vecindarios entrega un margen validado de USD 6.579.810 (+USD 3.445 frente a los vuelos fijos), con 20 cambios, 80.06% como mínimo por avión y 95.69% de demanda atendida.
