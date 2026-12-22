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

Los pares de estados con más viajes son vecinos (por ejemplo, Nueva Jersey ↔ Nueva York y Kansas ↔ Misuri), y los
viajes en ambos sentidos son casi iguales.

## 3.3 Modelos de movilidad

Además de los viajes observados, se calcularon dos modelos teóricos de movilidad, para evaluar si pueden reemplazar
a los datos donde no existen. En ambos, $m$ son las oportunidades de cada condado (sus llegadas totales):

- **OO (*Opportunity Only*):** la probabilidad de viajar de *i* a *j* es proporcional a $m_j / (m_i + m_j)$. Solo
  considera el origen y el destino.
- **OPS (*Opportunity Priority Selection*, Liu y Yan, 2020):** proporcional a $m_j / (m_i + s_{ij} + m_j)$, donde
  $s_{ij}$ son las oportunidades dentro del círculo de radio $d_{ij}$ alrededor de *i*. Si hay muchos destinos más
  cerca, ir lejos es menos probable: así el modelo incorpora el efecto de la distancia.

![Esquema de los modelos OO y OPS](../figures/oo_ops_esquema_es.png)

A escala nacional, $s_{ij}$ se calcula ordenando los condados por distancia y acumulando oportunidades, lo que evita
construir un arreglo de $N^3$ celdas.

## 3.4 Resultados de los modelos

La similitud con los viajes observados se midió con el índice CPC (*Common Part of Commuters*; 1 = idéntico), en los
18 estados con matrices calculadas (2019–2021) y en la red nacional (15-feb a 6-jun-2020):

| Modelo | Escala | CPC |
|---|---|---|
| OPS | Estados (mediana de 18) | **0,64** |
| OO | Estados (mediana de 18) | 0,37 |
| OPS | Nacional | 0,43 |

![CPC de los modelos por estado](../figures/cpc_modelos_es.png)

- El OPS se parece más a los viajes observados que el OO en **los 18 estados**.
- A escala nacional, el CPC del OPS baja a 0,43: los viajes largos entre estados son más difíciles de predecir con un
  modelo teórico. Para trabajar con el país completo se necesitan los datos observados.
