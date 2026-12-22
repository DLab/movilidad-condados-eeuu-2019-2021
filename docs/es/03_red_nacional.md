# 3. Descripción de la base y red nacional

[English](../en/) · **Español**

## 3.1 Red nacional (producto derivado)

A partir de la base 2019–2021 se armó una red nacional diaria (todos los condados contra todos) para el periodo
que usa el modelo epidemiológico del laboratorio. No es una base distinta: es un recorte de la misma base, ordenado
como matriz.


- **Fuentes:** las bases de viajes dentro de cada estado (51, incluido el Distrito de Columbia) y la base de viajes
  entre estados, todas corregidas según el [capítulo 2](02_correccion_datos.md).
- **Periodo:** 15-feb a 6-jun-2020 (113 días), primera ola de COVID-19. Puede generarse para cualquier otro
  periodo de 2019–2021 con `construir_red_nacional.py --inicio --fin`.
- **Tamaño:** 3.142 condados × 3.142 condados × 113 días.
- **Decisiones:** un par sin registro un día equivale a cero viajes; el 29-feb-2020 se interpola.

## 3.2 Descripción

| Indicador | Valor |
|---|---|
| Viajes entre condados, 15-feb-2020 | 16,9 millones por día |
| Viajes entre condados, 11-abr-2020 | 7,1 millones por día (−58 %) |
| Viajes entre condados, 6-jun-2020 | 13,5 millones por día |
| Viajes que cruzan de un estado a otro | 18,2 % del total (15,6–21,3 % según el día) |

![Viajes diarios entre condados](../figures/viajes_diarios_es.png)

**Cómo leer el gráfico.** La línea azul es el número de viajes entre condados de todo el país cada día. El zigzag es
el ciclo semanal: los días de semana se viaja más que los fines de semana; por eso las tres fechas marcadas son
sábados (15-feb, 11-abr y 6-jun), para comparar días equivalentes. El 12-abr (Domingo de Pascua, con un brote de
tornados) es el día más bajo, pero es atípico y no se usa como referencia. La línea naranja (eje derecho) es el
porcentaje de viajes que cruzan de un estado a otro: se mantiene cerca del 18 %, es decir, se viajó mucho menos,
pero la proporción entre viajes dentro y fuera del estado cambió poco.

Los pares de estados con más viajes son vecinos (por ejemplo, Nueva Jersey ↔ Nueva York y Kansas ↔ Misuri), y los
viajes en ambos sentidos son casi iguales.

## 3.3 Modelos de movilidad

**¿Para qué se comparó con modelos?** La base contiene los viajes reales, y es lo que se usa. Pero los datos de
Cuebiq cubren solo EE. UU. en 2019–2021. Si en otro país, año o epidemia no hubiera datos de este tipo, la pregunta
es si una fórmula sencilla podría estimar a dónde viaja la gente. Para responderla, se compararon dos fórmulas
(modelos) con los viajes reales.

En ambas, $m$ son las **oportunidades** de cada condado: cuántos viajes llegan a él (qué tan atractivo es como
destino).

- **OO (*Opportunity Only*):** la probabilidad de viajar de *i* a *j* es proporcional a $m_j / (m_i + m_j)$. Solo
  mira el origen y el destino; la distancia no importa.
- **OPS (*Opportunity Priority Selection*, Liu y Yan, 2020):** proporcional a $m_j / (m_i + s_{ij} + m_j)$, donde
  $s_{ij}$ son las oportunidades de todos los condados más cercanos a *i* que *j* (dentro del círculo de radio
  $d_{ij}$). Si hay mucho que ofrecer en el camino, es menos probable llegar hasta *j*: así el modelo incorpora el
  efecto de la distancia.

![Esquema de los modelos OO y OPS](../figures/oo_ops_esquema_es.png)

**Ejemplo.** Con un origen de $m_i = 100$ y un destino de $m_j = 100$, OO da siempre 0,50. OPS da 0,50 si el destino
está al lado ($s_{ij} = 0$), pero 0,10 si en el camino hay $s_{ij} = 800$: el mismo destino es cinco veces menos
probable si está lejos.

**Detalle de cálculo.** A escala nacional, $s_{ij}$ se obtiene ordenando los condados por distancia desde cada
origen y sumando sus oportunidades, en vez de revisar cada condado contra cada par (3.142³ ≈ 31 mil millones de
combinaciones).

## 3.4 Resultados de los modelos

**Cómo se midió.** Cada día se tomó de la base cuántos viajes salieron de cada condado, y cada modelo repartió esos
viajes entre los destinos según su fórmula. Ese reparto se comparó con los viajes reales del mismo día usando el
índice **CPC** (*Common Part of Commuters*), una medida habitual para comparar modelos de movilidad: es la fracción
de viajes que coinciden entre el modelo y la realidad (1 = todos coinciden; 0,64 = coinciden 64 de cada 100).

Se calculó en los **18 estados** que tienen matrices por estado y en la **red nacional**, que incluye los 3.142
condados. Los 18 estados son los que se trabajaron durante la construcción de la base, y no se eligieron por su
resultado:

| Grupo | Estados | Motivo |
|---|---|---|
| Estados con condados corregidos | AK, CA, CO, GA, HI, MO, MS, ND, NJ, OH, SC, SD, TX, VA (14) | Revisar sus matrices después de la corrección; el CPC se calculó con la matriz ya corregida |
| Prototipo | NY (1) | Primer estado trabajado |
| Pruebas del proceso por estado | CT, MA, RI (3) | Probar el procedimiento antes de aplicarlo al resto |

Calcular los 51 estados es posible con `od_modelos_estado.py`. Resultados:

| Modelo | Escala | CPC |
|---|---|---|
| OPS | Estados (mediana de 18) | **0,64** |
| OO | Estados (mediana de 18) | 0,37 |
| OPS | Nacional (3.142 condados) | 0,43 |

![CPC de los modelos por estado](../figures/cpc_modelos_es.png)

**Cómo leer el gráfico.** Cada columna es un estado. El punto gris es el CPC de OO y el azul el de OPS; la línea
vertical entre ambos muestra cuánto mejora OPS. La línea naranja es el CPC de OPS para el país completo.

**Qué muestra.**
- OPS acierta más que OO en **los 18 estados**: considerar la distancia mejora la estimación. La diferencia es
  mayor en estados extensos (como Virginia o Texas) y menor en estados pequeños (como Hawái o Rhode Island).
- A escala nacional, el CPC de OPS baja a **0,43**: los viajes largos entre estados son más difíciles de predecir.

**Conclusión.** Un modelo teórico sirve como aproximación cuando no hay datos, pero no reemplaza a los datos
observados: para el país completo acierta menos de la mitad de los viajes, y además necesita los totales reales de
cada condado. Por eso la base de viajes observados es necesaria.
