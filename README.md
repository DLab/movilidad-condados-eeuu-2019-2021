# movilidad-condados-eeuu-2019-2021

**English** · [Español](README.es.md)

## County-to-county mobility database for the United States, 2019–2021

This repository documents how a daily database of trips between the 3,142 counties of the United States
(2019–2021) was built from anonymous, aggregated mobility data from mobile devices (Cuebiq), how counties with missing data were detected and corrected,
and how the national travel network used by the laboratory's epidemiological model was assembled.

## Summary

| Indicator | Value |
|---|---|
| Period | 1 Jan 2019 – 31 Dec 2021 (days without data: 31 Aug 2019 and 29 Feb 2020) |
| Counties | 3,142 |
| Trips between counties in different states | 2019: 1,193 M · 2020: 903 M (−24%) · 2021: 1,211 M |
| Corrected counties (2020) | 41: 22 by redistribution, 19 with LATC |
| Drop in trips during lockdown | 16.9 M per day (15 Feb 2020) → 7.1 M (11 Apr 2020), −58% |

## Contents

| Document | Content |
|---|---|
| [`docs/en/01_data.md`](docs/en/01_data.md) | Data sources and database structure |
| [`docs/en/02_data_correction.md`](docs/en/02_data_correction.md) | Counties missing from Cuebiq and how they were corrected |
| [`docs/en/03_national_network.md`](docs/en/03_national_network.md) | National travel network and mobility models |
| [`docs/en/04_limitations.md`](docs/en/04_limitations.md) | Limitations |
| [`code/README.md`](code/README.md) | Scripts, execution order and requirements |
| [`data/README.md`](data/README.md) | Data used and where to obtain it |

## Workflow

```mermaid
flowchart LR
    A[Cuebiq 2019–2021<br/>flow_network, total_flows] --> B[State and<br/>interstate databases]
    B --> C[Correction of<br/>41 missing counties]
    C --> D[National network<br/>3,142 × 3,142 per day]
```

## Data

- **County coordinates:** U.S. Census Bureau ([download](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_counties_national.zip)).
- Cuebiq data (including the corrected database) are not distributed, under the terms of the data licence. The code,
  methods and aggregated results are published; anyone with access to Cuebiq data can rebuild the database with the scripts.

## Key concepts

| Concept | In plain terms | Where it is explained |
|---|---|---|
| **Redistribution** | Rebuilding the trips of a county without data from a neighbouring reference county | [Ch. 2](docs/en/02_data_correction.md) |
| **LATC** | A method that fills missing data by learning which counties move in similar ways | [Ch. 2](docs/en/02_data_correction.md) |
| **WAPE** | A method's error: the share of real trips it got wrong (lower is better) | [Ch. 2](docs/en/02_data_correction.md) |
| **OO / OPS** | Formulas that estimate where people travel; OPS also accounts for distance | [Ch. 3](docs/en/03_national_network.md) |
| **CPC** | The share of trips that match between a model and reality (1 = all) | [Ch. 3](docs/en/03_national_network.md) |
| **`fraction_out`** | Share of devices that leave their county each day | [Ch. 1](docs/en/01_data.md) |

## How to cite

Fundación Ciencia & Vida (2026). *movilidad-condados-eeuu-2019-2021: County-to-county mobility database for the
United States, 2019–2021* [code and documentation]. DLab – Bioinspired Artificial Intelligence Laboratory. https://github.com/DLab/movilidad-condados-eeuu-2019-2021

See also `CITATION.cff`.

## Authors and acknowledgements

**Author:** DLab – Bioinspired Artificial Intelligence Laboratory, Fundación Ciencia & Vida (Chile).

**Contributors:** Joaquín Pizarro (database construction, correction of missing counties, code and documentation);
Alejandro Bernardin (supervision).

**Acknowledgements:** Nicole Krumm, for previous work on mobility matrices and the OO/OPS models in the
laboratory; Gianfranco Giglio, for organising the Cuebiq data on the laboratory server.

**Data:** Mobility data provided by Cuebiq.

**Funding**

This work was supported by the Agencia Nacional de Investigación y Desarrollo (ANID), Project FONDECYT Exploración
13240042. Partial support was provided by Centro Basal Ciencia & Vida FB210008. This material is based upon
work supported by the Air Force Office of Scientific Research under award FA9550-24-1-0001. Any opinions, findings,
conclusions, or recommendations are those of the authors and do not necessarily reflect the views of the United States
Air Force.

## Licence

- **Code:** MIT (see [`LICENSE`](LICENSE)).
- **Documentation and figures:** CC BY 4.0 (see [`LICENSE-docs`](LICENSE-docs)).
- No Cuebiq data are included.

## References

- Chen, X., Lei, M., Saunier, N. and Sun, L. (2022). Low-rank autoregressive tensor completion for spatiotemporal traffic data imputation. *IEEE Transactions on Intelligent Transportation Systems*, 23(8), 12301–12310. https://doi.org/10.1109/TITS.2021.3113608
- Liu, E.-J. and Yan, X.-Y. (2020). A universal opportunity model for human mobility. *Scientific Reports*, 10, 4657. https://doi.org/10.1038/s41598-020-61613-y
