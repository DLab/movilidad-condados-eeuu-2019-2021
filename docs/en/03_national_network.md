# 3. Database description and national network

**English** · [Español](../es/)

## 3.1 National network (derived product)

From the 2019–2021 database, a daily national network (every county against every county) was built for the period
used by the laboratory's epidemiological model. It is not a separate database: it is a subset of the same database,
arranged as a matrix.

- **Sources:** the within-state trip databases (51, including the District of Columbia) and the interstate trip
  database, all corrected as described in [chapter 2](02_data_correction.md).
- **Period:** 15 Feb – 6 Jun 2020 (113 days), first COVID-19 wave. It can be generated for any other period of
  2019–2021 with `construir_red_nacional.py --inicio --fin`.
- **Size:** 3,142 counties × 3,142 counties × 113 days.
- **Decisions:** a pair without a record on a given day counts as zero trips; 29 Feb 2020 is interpolated.

## 3.2 Description

| Indicator | Value |
|---|---|
| Trips between counties, 15 Feb 2020 | 16.9 million per day |
| Trips between counties, 11 Apr 2020 | 7.1 million per day (−58%) |
| Trips between counties, 6 Jun 2020 | 13.5 million per day |
| Trips crossing state lines | 18.2% of the total (15.6–21.3% depending on the day) |

The state pairs with the most trips are neighbours (for example, New Jersey ↔ New York and Kansas ↔ Missouri), and
trips in both directions are almost equal.

## 3.3 Mobility models

In addition to observed trips, a theoretical mobility model was computed to assess whether it can replace the data
where they do not exist:

- **OPS (*Opportunity Priority Selection*, Liu and Yan, 2020):** the probability of travelling from *i* to *j* is
  proportional to $m_j / (m_i + s_{ij} + m_j)$, where $m$ are opportunities (total arrivals to the county) and
  $s_{ij}$ are the opportunities within the circle of radius $d_{ij}$ around *i*.
- At national scale, $s_{ij}$ is computed by sorting counties by distance and accumulating opportunities, which avoids
  building an array of $N^3$ cells.
- Similarity to observed trips (*Common Part of Commuters*, 1 = identical): 0.43 at national scale, lower than within
  states (≈ 0.6) because long interstate trips are harder to predict.
