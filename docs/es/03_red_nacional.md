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

Los pares de estados con más viajes son vecinos (por ejemplo, Nueva Jersey ↔ Nueva York y Kansas ↔ Misuri), y los
viajes en ambos sentidos son casi iguales.

## 3.3 Modelos de movilidad

Además de los viajes observados, se calculó un modelo teórico de movilidad, para evaluar si puede reemplazar
a los datos cuando no existen:

- **OPS (*Opportunity Priority Selection*, Liu y Yan, 2020):** la probabilidad de viajar de *i* a *j* es
  proporcional a $m_j / (m_i + s_{ij} + m_j)$, donde $m$ son las oportunidades (llegadas totales del condado) y
  $s_{ij}$ las oportunidades dentro del círculo de radio $d_{ij}$ alrededor de *i*.
- A escala nacional, $s_{ij}$ se calcula ordenando los condados por distancia y acumulando oportunidades, lo que
  evita construir un arreglo de $N^3$ celdas.
- Similitud con los viajes observados (*Common Part of Commuters*, 1 = idéntico): 0,43 a escala nacional, menor que
  dentro de los estados (≈ 0,6) porque los viajes largos entre estados son más difíciles de predecir.

