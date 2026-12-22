# 1. Data

**English** · [Español](../es/)

## 1.1 Sources

Cuebiq data are **anonymous and aggregated**: they report counts of devices travelling between counties per day, with no
information about individuals.

| Input | Source | Period | Use |
|---|---|---|---|
| `flow_network` | Cuebiq | 2019–2021, daily | Trips between pairs of counties |
| `total_flows` | Cuebiq | 2019–2021, daily | `fraction_out`: share of devices that leave their county each day; also used to validate the reference counties |
| `cmi` | Cuebiq | Daily | Shelter-in-place index per county. Auxiliary: used only to list gaps and by the initial hybrid estimator (optional) |
| `relocation` | Cuebiq | Daily | Not used in this work |
| County coordinates | U.S. Census Bureau, *2020 Gazetteer Files* | 2020 | Distances between counties (OPS model) |

### External data downloads

| File | Link |
|---|---|
| `2020_Gaz_counties_national.zip` (Census, public domain) | https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_counties_national.zip |

Cuebiq delivered four daily products (`flow_network`, `total_flows`, `cmi` and `relocation`). The database is built
from the first two; `cmi` is auxiliary and `relocation` was not used. Cuebiq data have no public download.

## 1.2 Geographic unit

- Counties are identified by their 5-digit FIPS code (2 digits for the state + 3 for the county).
- The network has **3,142 counties**: the 3,143 official 2020 counties, minus Chugach (02063) and Copper River
  (02066), plus Valdez-Cordova (02261). Cuebiq uses the code prior to the 2019 split of Valdez-Cordova.
- The Census currently lists 3,144 units because Connecticut replaced its counties with 9 planning regions in 2022,
  after the period covered by the data.

## 1.3 Structure of the corrected database (not distributed)

The scripts produce:
- one database per state with trips within the state, plus correction files (redistribution and estimates) that are
  combined when the data are read, so the original data are never overwritten;
- one national database of interstate trips, already corrected.

The database is not published because it contains Cuebiq data; this description allows anyone with their own access
to rebuild it. Main columns:

| Column | Type | Description |
|---|---|---|
| `fecha` | date | Day |
| `fips_a`, `county_name_a` | integer, text | County A (FIPS code and name) |
| `fips_b`, `county_name_b` | integer, text | County B |
| `salidas_a_b` | integer | Trips from A to B |
| `llegadas_b_a` | integer | Trips from B to A |
| `total_salidas_a`, `total_llegadas_a` | integer | Total departures from A and arrivals to A on that day |
| `tipo` | text | `observado` (observed), `reparto` (redistributed) or `estimado` (estimated); see [correction](02_data_correction.md) |

Notes:
- Only pairs with trips are included. A missing pair means zero recorded trips.
- Trips within a single county are not included.
- 31 Aug 2019 and 29 Feb 2020 have no data in Cuebiq (1,094 of 1,096 days).

## 1.4 Share of devices leaving each county (not distributed)

`fraction_out` (Cuebiq `total_flows` table) is corrected when read: ratio imputation for the 41 affected counties and
an adjustment for the reference counties (see [chapter 2](02_data_correction.md)).
