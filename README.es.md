# movilidad-condados-eeuu-2019-2021

[English](README.md) · **Español**

## Base de movilidad entre condados de EE. UU., 2019–2021

Este repositorio documenta cómo se construyó, a partir de datos anónimos y agregados de movilidad de teléfonos móviles (Cuebiq), una base diaria de
viajes entre los 3.142 condados de EE. UU. para 2019–2021, cómo se detectaron y corrigieron los condados sin datos,
y cómo se armó la red nacional de viajes que usa el modelo epidemiológico del laboratorio.

## Resumen

| Indicador | Valor |
|---|---|
| Periodo | 1-ene-2019 a 31-dic-2021 (días sin datos: 31-ago-2019 y 29-feb-2020) |
| Condados | 3.142 |
| Viajes entre condados de distinto estado | 2019: 1.193 M · 2020: 903 M (−24 %) · 2021: 1.211 M |
| Condados corregidos (2020) | 41: 22 por reparto, 19 con LATC |
| Caída de viajes en la cuarentena | 16,9 M diarios (15-feb-2020) → 7,1 M (11-abr-2020), −58 % |

## Contenido

| Documento | Contenido |
|---|---|
| [`docs/es/01_datos.md`](docs/es/01_datos.md) | Fuentes de datos y estructura de la base |
| [`docs/es/02_correccion_datos.md`](docs/es/02_correccion_datos.md) | Condados sin datos en Cuebiq y cómo se corrigieron |
| [`docs/es/03_red_nacional.md`](docs/es/03_red_nacional.md) | Red nacional de viajes y modelos de movilidad |
| [`docs/es/04_limitaciones.md`](docs/es/04_limitaciones.md) | Limitaciones |
| [`code/README.es.md`](code/README.es.md) | Scripts, orden de ejecución y requisitos |
| [`data/README.es.md`](data/README.es.md) | Qué datos se usan y dónde obtenerlos |

## Flujo de trabajo

```mermaid
flowchart LR
    A[Cuebiq 2019–2021<br/>flow_network, total_flows] --> B[Bases por estado<br/>y entre estados]
    B --> C[Corrección de<br/>41 condados sin datos]
    C --> D[Red nacional<br/>3.142 × 3.142 por día]
```

## Datos

- **Coordenadas de condados:** U.S. Census Bureau ([descarga](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_counties_national.zip)).
- Los datos de Cuebiq (incluida la base corregida) no se distribuyen, por contrato. Se publican el código, el método
  y los resultados agregados; quien tenga acceso a Cuebiq puede reconstruir la base con los scripts.

## Conceptos clave

| Concepto | En simple | Dónde se explica |
|---|---|---|
| **Reparto** | Reconstruir los viajes de un condado sin datos a partir de un condado vecino de referencia | [Cap. 2](docs/es/02_correccion_datos.md) |
| **LATC** | Método que completa datos faltantes aprendiendo qué condados se mueven de forma parecida | [Cap. 2](docs/es/02_correccion_datos.md) |
| **WAPE** | Error de un método: qué porcentaje de los viajes reales no acertó (menor es mejor) | [Cap. 2](docs/es/02_correccion_datos.md) |
| **OO / OPS** | Fórmulas que estiman a dónde viaja la gente; OPS además considera la distancia | [Cap. 3](docs/es/03_red_nacional.md) |
| **CPC** | Qué fracción de los viajes coincide entre un modelo y la realidad (1 = todos) | [Cap. 3](docs/es/03_red_nacional.md) |
| **`fraction_out`** | Fracción de dispositivos que sale de su condado cada día | [Cap. 1](docs/es/01_datos.md) |

## Cómo citar

Fundación Ciencia & Vida (2026). *movilidad-condados-eeuu-2019-2021: Base de movilidad entre condados de EE. UU.,
2019–2021* [código y documentación]. DLab – Laboratorio de Inteligencia Artificial Bioinspirada. https://github.com/DLab/movilidad-condados-eeuu-2019-2021

Ver también `CITATION.cff`.

## Autoría y agradecimientos

**Autoría:** DLab – Laboratorio de Inteligencia Artificial Bioinspirada, Fundación Ciencia & Vida (Chile).

**Contribuyentes:** Joaquín Pizarro (construcción de la base, corrección de los condados sin datos, código y
documentación); Alejandro Bernardin (supervisión).

**Agradecimientos:** Nicole Krumm, por el trabajo previo con matrices de movilidad y los modelos
OO/OPS en el laboratorio; Gianfranco Giglio, por la organización de los datos de Cuebiq en el
servidor del laboratorio.

**Datos:** Datos de movilidad provistos por Cuebiq.

**Financiamiento**

Este trabajo fue financiado por la Agencia Nacional de Investigación y Desarrollo (ANID), Proyecto FONDECYT Exploración
13240042. Se recibió apoyo parcial del Centro Basal Ciencia & Vida FB210008. Este material se basa en trabajo financiado
por la Air Force Office of Scientific Research bajo el proyecto FA9550-24-1-0001. Las opiniones, hallazgos, conclusiones
o recomendaciones son de los autores y no reflejan necesariamente la posición de la Fuerza Aérea de los Estados Unidos.

## Licencia

- **Código:** MIT (ver [`LICENSE`](LICENSE)).
- **Documentación y figuras:** CC BY 4.0 (ver [`LICENSE-docs`](LICENSE-docs)).
- No incluye datos de Cuebiq.

## Referencias

- Chen, X., Lei, M., Saunier, N. y Sun, L. (2022). Low-rank autoregressive tensor completion for spatiotemporal traffic data imputation. *IEEE Transactions on Intelligent Transportation Systems*, 23(8), 12301–12310. https://doi.org/10.1109/TITS.2021.3113608
- Liu, E.-J. y Yan, X.-Y. (2020). A universal opportunity model for human mobility. *Scientific Reports*, 10, 4657. https://doi.org/10.1038/s41598-020-61613-y
