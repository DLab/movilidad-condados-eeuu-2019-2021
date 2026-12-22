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

![Daily trips between counties](../figures/viajes_diarios_en.png)

**How to read the chart.** The blue line is the number of trips between counties across the country each day. The
zigzag is the weekly cycle: people travel more on weekdays than at weekends, so the three marked dates are Saturdays
(15 Feb, 11 Apr and 6 Jun), to compare equivalent days. 12 Apr (Easter Sunday, with a tornado outbreak) is the lowest
day, but it is atypical and is not used as a reference. The orange line (right axis) is the share of trips crossing
state lines: it stays close to 18%, meaning that people travelled much less, but the split between in-state and
interstate trips changed little.

The state pairs with the most trips are neighbours (for example, New Jersey ↔ New York and Kansas ↔ Missouri), and
trips in both directions are almost equal.

## 3.3 Mobility models

**Why compare with models?** The database holds real trips, and that is what is used. But Cuebiq data only cover
the United States in 2019–2021. If no data of this kind existed for another country, year or epidemic, the question
is whether a simple formula could estimate where people travel. To answer it, two formulas (models) were compared
with the real trips.

In both, $m$ are the **opportunities** of each county: how many trips arrive there (how attractive it is as a
destination).

- **OO (*Opportunity Only*):** the probability of travelling from *i* to *j* is proportional to $m_j / (m_i + m_j)$.
  It only looks at the origin and the destination; distance does not matter.
- **OPS (*Opportunity Priority Selection*, Liu and Yan, 2020):** proportional to $m_j / (m_i + s_{ij} + m_j)$, where
  $s_{ij}$ are the opportunities of all counties closer to *i* than *j* (within the circle of radius $d_{ij}$). If
  there is a lot on offer along the way, reaching *j* is less likely: this is how the model captures distance.

![Diagram of the OO and OPS models](../figures/oo_ops_esquema_en.png)

**Example.** With an origin of $m_i = 100$ and a destination of $m_j = 100$, OO always gives 0.50. OPS gives 0.50 if
the destination is next door ($s_{ij} = 0$), but 0.10 if there are $s_{ij} = 800$ opportunities along the way: the
same destination is five times less likely when it is far away.

**Computational note.** At national scale, $s_{ij}$ is obtained by sorting counties by distance from each origin and
summing their opportunities, instead of checking every county against every pair (3,142³ ≈ 31 billion combinations).

## 3.4 Model results

**How it was measured.** Each day, the number of trips leaving each county was taken from the database, and each
model distributed those trips among destinations according to its formula. That distribution was compared with the
real trips of the same day using the **CPC** index (*Common Part of Commuters*), a standard measure for comparing
mobility models: the share of trips that match between the model and reality (1 = all match; 0.64 = 64 out of 100
match).

It was computed for the **18 states** with state-level matrices and for the **national network**, which includes all
3,142 counties. The 18 states are those worked on while building the database, and they were not chosen for their
results:

| Group | States | Reason |
|---|---|---|
| States with corrected counties | AK, CA, CO, GA, HI, MO, MS, ND, NJ, OH, SC, SD, TX, VA (14) | Checking their matrices after the correction; the CPC was computed on the corrected matrix |
| Prototype | NY (1) | First state worked on |
| Tests of the state-level procedure | CT, MA, RI (3) | Testing the procedure before applying it to the rest |

All 51 states can be computed with `od_modelos_estado.py`. Results:

| Model | Scale | CPC |
|---|---|---|
| OPS | States (median of 18) | **0.64** |
| OO | States (median of 18) | 0.37 |
| OPS | National (3,142 counties) | 0.43 |

![CPC of the models by state](../figures/cpc_modelos_en.png)

**How to read the chart.** Each column is a state. The grey dot is the OO CPC and the blue dot the OPS CPC; the
vertical line between them shows how much OPS improves. The orange line is the OPS CPC for the whole country.

**What it shows.**
- OPS matches better than OO in **all 18 states**: accounting for distance improves the estimate. The gap is larger
  in large states (such as Virginia or Texas) and smaller in small states (such as Hawaii or Rhode Island).
- At national scale, the OPS CPC drops to **0.43**: long interstate trips are harder to predict.

**Conclusion.** A theoretical model is a useful approximation when no data exist, but it does not replace observed
data: for the whole country it gets fewer than half of the trips right, and it still needs each county's real
totals. This is why the database of observed trips is needed.
