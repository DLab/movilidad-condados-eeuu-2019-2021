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
