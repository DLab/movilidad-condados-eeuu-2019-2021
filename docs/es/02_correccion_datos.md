# 2. Corrección de condados sin datos

[English](../en/02_data_correction.md) · **Español**

## 2.1 Problema

En 2020, **41 condados** no tienen viajes en `flow_network` durante algunos meses (principalmente enero, marzo y
abril). Esos condados tampoco tienen `fraction_out` en `total_flows` entre el 1-ene y el 5-may-2020. Sin corregirlo,
la red de viajes tendría huecos justo en el inicio de la pandemia.

## 2.2 Tratamiento

| Grupo | N.º | Método |
|---|---|---|
| Condados con un condado vecino de referencia confiable | 22 | **Reparto**: los viajes se reconstruyen a partir del condado vecino de referencia, usando las proporciones de febrero de 2020 |
| Condados sin vecino de referencia confiable | 19 | **LATC** (Chen et al., 2022): completación de tensores que aprende qué pares de condados se mueven de forma parecida |

### Los métodos, en simple

**Reparto.** Para cada condado sin datos se busca un condado vecino *de referencia*: uno cuyos viajes, en los meses
sin datos, se parecen a lo que el condado faltante hacía en febrero de 2020, cuando ambos tenían datos propios. Los
viajes del condado faltante se reconstruyen a partir de los de ese vecino, aplicando la proporción que había entre
ambos en febrero. *Ejemplo:* si en febrero el condado faltante hacía el 30 % de los viajes de la pareja hacia cierto
destino, en los meses sin datos se le asigna el 30 % de los viajes registrados para la pareja. Se usa cuando la
información existe en los datos y solo hay que asignarla al condado correcto.

**LATC** (*Low-Rank Autoregressive Tensor Completion*). Los viajes se pueden ordenar como una gran tabla de tres
dimensiones: condado de origen × condado de destino × día. Los condados sin datos son huecos en esa tabla. LATC
completa los huecos aprovechando dos regularidades: muchos pares de condados se mueven de forma parecida entre sí
(*bajo rango*), y los viajes de un día se parecen a los de los días anteriores, con un ciclo semanal
(*autorregresivo*). Es como completar una planilla con celdas vacías usando las filas que se comportan igual. Se usa
cuando no hay un vecino confiable del cual reconstruir los viajes.

**Estimador híbrido.** Alternativa más simple, usada como punto de comparación: viajes de febrero de 2020 × caída de
los viajes del estado en ese mes × ajuste por el índice de confinamiento del condado (`cmi`).

**WAPE** (*Weighted Absolute Percentage Error*). Error absoluto total dividido por el valor real total. Un WAPE de 0,17
significa que, sumando todos los pares, el método se equivocó en un 17 % de los viajes reales. Menor es mejor.

**Elección del condado de referencia.** Ajuste conjunto por estado (mínimos cuadrados no negativos) que compara el
perfil de destinos de cada condado sin datos en febrero de 2020 con los viajes de los candidatos cercanos en los meses
sin datos. Se aceptó un candidato si el ajuste era claro, o posible con R² ≥ 0,5 y a ≤ 50 km. La elección se validó
con datos independientes de `total_flows`.

**Elección de LATC.** En una prueba con datos reales ocultos (Colorado y Virginia: se escondieron enero y
marzo–abril de 2020 en 4 condados con datos completos por estado), LATC tuvo el menor error mediano por par en
enero, marzo y abril en ambos estados, frente a un estimador híbrido y a copiar febrero (WAPE mediano en abril:
Colorado 0,17 frente a 0,24 del híbrido; Virginia 0,09 frente a 0,21). En el total de salidas de cada condado,
LATC fue peor que el híbrido en algunos meses (Colorado, marzo: 0,09 frente a 0,05).

**`fraction_out`.** En los condados sin datos, imputación por razón (mediana diaria del estado × razón promedio del
condado respecto de esa mediana). En los condados de referencia, ajuste del periodo sin datos según la validación
con `total_flows`.

**Viajes entre estados.** Se aplicó el mismo criterio a los viajes que cruzan fronteras estatales (reparto para los
condados con vecino de referencia; estimación proporcional a la caída del estado para el resto). En los días
afectados, los viajes totales cambiaron +0,14 %.

## 2.3 Pérdida de códigos de condado en 2021

Desde el 14-abr-2021, el archivo anual de `flow_network` de 2021 pierde el código FIPS en la mayoría de sus filas
(76 % en Nueva York). Esos días se reconstruyeron con las descargas diarias, que sí conservan el código, y 9 fechas
sin descarga diaria se recuperaron por nombre de condado. En la base entre estados se descartaron 98.958 filas con
nombres ambiguos (condados y ciudades homónimos del mismo estado, como Fairfax, Baltimore o St. Louis).

## 2.4 Días sin datos

Solo el 29-feb-2020 se trató como día sin datos (menos de 5 % de la mediana de viajes). El 12-abr-2020 (Domingo de
Pascua, con un brote de 141 tornados en el sur del país) es el día con menos viajes del periodo, pero es un dato
real y se conservó: los estados con tornados cayeron 21,2 % respecto del domingo anterior, frente a 11,5 % en el
resto.
