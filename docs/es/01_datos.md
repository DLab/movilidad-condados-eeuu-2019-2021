# 1. Datos

[English](../en/) · **Español**

## 1.1 Fuentes

Los datos de Cuebiq son **anónimos y agregados**: informan cuántos dispositivos viajan entre condados cada día, sin
información de personas.

| Insumo | Fuente | Periodo | Uso |
|---|---|---|---|
| `flow_network` | Cuebiq | 2019–2021, diario | Viajes entre pares de condados |
| `total_flows` | Cuebiq | 2019–2021, diario | `fraction_out`: fracción de dispositivos que sale de su condado cada día; también se usa para validar los condados de referencia |
| `cmi` | Cuebiq | Diario | Índice de confinamiento por condado. Auxiliar: solo se usa para listar huecos y en el estimador híbrido inicial (opcional) |
| `relocation` | Cuebiq | Diario | No se usó en este trabajo |
| Coordenadas de condados | U.S. Census Bureau, *2020 Gazetteer Files* | 2020 | Distancias entre condados (modelo OPS) |

### Descargas de datos externos

| Archivo | Enlace |
|---|---|
| `2020_Gaz_counties_national.zip` (Census, dominio público) | https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_counties_national.zip |

Cuebiq entregó cuatro productos diarios (`flow_network`, `total_flows`, `cmi` y `relocation`). La base se construye
con los dos primeros; `cmi` es auxiliar y `relocation` no se usó. Los datos de Cuebiq no tienen descarga pública.

## 1.2 Unidad geográfica

- Se usan los condados con código FIPS de 5 dígitos (2 del estado + 3 del condado).
- La red tiene **3.142 condados**: los 3.143 oficiales de 2020, menos Chugach (02063) y Copper River (02066), más
  Valdez-Cordova (02261). Cuebiq usa el código anterior a la división de Valdez-Cordova en 2019.
- Hoy el Censo cuenta 3.144 unidades porque Connecticut reemplazó sus condados por 9 regiones de planificación en
  2022, después del periodo de los datos.

## 1.3 Estructura de la base corregida (no se distribuye)

Los scripts generan:
- una base por estado con los viajes dentro del estado, más archivos de corrección (reparto y estimaciones) que se
  combinan al leerla, de modo que el dato original nunca se sobrescribe;
- una base nacional con los viajes entre estados, ya corregida.

La base no se publica porque contiene datos de Cuebiq; esta descripción permite reconstruirla con acceso propio.
Columnas principales:

| Columna | Tipo | Descripción |
|---|---|---|
| `fecha` | fecha | Día |
| `fips_a`, `county_name_a` | entero, texto | Condado A (código FIPS y nombre) |
| `fips_b`, `county_name_b` | entero, texto | Condado B |
| `salidas_a_b` | entero | Viajes de A hacia B |
| `llegadas_b_a` | entero | Viajes de B hacia A |
| `total_salidas_a`, `total_llegadas_a` | entero | Total de salidas desde A y de llegadas a A ese día |
| `tipo` | texto | `observado`, `reparto` o `estimado` (ver [corrección](02_correccion_datos.md)) |

Notas:
- Solo se incluyen pares con viajes. Un par ausente significa cero viajes registrados.
- No incluye viajes dentro de un mismo condado.
- El 31-ago-2019 y el 29-feb-2020 no tienen datos en Cuebiq (1.094 de 1.096 días).

## 1.4 Fracción que sale de cada condado (no se distribuye)

`fraction_out` (tabla `total_flows` de Cuebiq) se corrige al leerla: imputación por razón en los 41 condados
afectados y ajuste de los condados de referencia (ver [capítulo 2](02_correccion_datos.md)).
