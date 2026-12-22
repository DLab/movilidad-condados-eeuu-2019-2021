# 2. Correction of counties without data

**English** · [Español](../es/02_correccion_datos.md)

## 2.1 Problem

In 2020, **41 counties** have no trips in `flow_network` for some months (mainly January, March and April). These
counties also have no `fraction_out` in `total_flows` between 1 Jan and 5 May 2020. Without a correction, the travel
network would have gaps right at the start of the pandemic.

## 2.2 Treatment

| Group | N | Method |
|---|---|---|
| Counties with a reliable neighbouring reference county | 22 | **Redistribution**: trips are rebuilt from the neighbouring reference county, using February 2020 proportions |
| Counties without a reliable reference county | 19 | **LATC** (Chen et al., 2022): tensor completion that learns which county pairs behave similarly |

### The methods, in plain terms

**Redistribution.** For each county without data, a neighbouring *reference* county is sought: one whose trips,
during the months without data, resemble what the missing county did in February 2020, when both had their own data.
The missing county's trips are rebuilt from those of that neighbour, applying the proportion between the two in
February. *Example:* if in February the missing county made 30% of the pair's trips to a given destination, during the
months without data it is assigned 30% of the trips recorded for the pair. It is used when the information exists in
the data and only needs to be assigned to the right county.

**LATC** (*Low-Rank Autoregressive Tensor Completion*). Trips can be arranged as a large three-dimensional table:
origin county × destination county × day. Counties without data are holes in that table. LATC fills the holes using
two regularities: many county pairs move in similar ways (*low rank*), and trips on one day resemble those of
previous days, with a weekly cycle (*autoregressive*). It is like filling a spreadsheet with empty cells using the rows
that behave alike. It is used when there is no reliable neighbour to rebuild the trips from.

**Hybrid estimator.** A simpler alternative, used as a benchmark: February 2020 trips × the state's drop in trips
that month × an adjustment for the county's shelter-in-place index (`cmi`).

**WAPE** (*Weighted Absolute Percentage Error*). Total absolute error divided by the total real value. A WAPE of 0.17
means that, summed over all pairs, the method was off by 17% of the real trips. Lower is better.

**Choosing the reference county.** Joint fit per state (non-negative least squares) comparing the February 2020
destination profile of each county without data with the trips of nearby candidates during the months without data.
A candidate was accepted if the fit was clear, or possible with R² ≥ 0.5 and ≤ 50 km away. The choice was validated
with independent data from `total_flows`.

**Choice of LATC.** In a test with hidden real data (Colorado and Virginia: January and March–April 2020 were hidden
in 4 counties with complete data per state), LATC had the lowest median per-pair error in January, March and April
in both states, compared with a hybrid estimator and with copying February (median WAPE in April: Colorado 0.17 vs
0.24 for the hybrid; Virginia 0.09 vs 0.21). For total departures per county, LATC was worse than the hybrid in some
months (Colorado, March: 0.09 vs 0.05).

**`fraction_out`.** For counties without data, ratio imputation (daily state median × the county's mean ratio to that
median). For reference counties, the period without data is adjusted according to the `total_flows` validation.

**Interstate trips.** The same criterion was applied to trips crossing state lines (redistribution for counties with
a reference county; an estimate proportional to the state's decline for the rest). On the affected days, total trips
changed by +0.14%.

## 2.3 Loss of county codes in 2021

From 14 Apr 2021, the annual 2021 `flow_network` file loses the FIPS code in most of its rows (76% in New York).
Those days were rebuilt from the daily downloads, which keep the code, and 9 dates without a daily download were
recovered by county name. In the interstate database, 98,958 rows with ambiguous names (counties and cities with the
same name in the same state, such as Fairfax, Baltimore or St. Louis) were discarded.

## 2.4 Days without data

Only 29 Feb 2020 was treated as a day without data (less than 5% of the median number of trips). 12 Apr 2020 (Easter
Sunday, with an outbreak of 141 tornadoes in the South) is the day with the fewest trips in the period, but it is a
real observation and was kept: states hit by tornadoes fell 21.2% relative to the previous Sunday, compared with 11.5%
elsewhere.
