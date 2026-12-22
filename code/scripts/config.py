"""
Rutas del proyecto.

Las rutas reales del servidor no se publican. Para ejecutar los scripts:
  - cree scripts/config_local.py (excluido de git) con BASE, FN_RAW y DOWN, o
  - defina las variables de entorno CUEBIQ_BASE, CUEBIQ_FN_RAW y CUEBIQ_DOWN.

BASE   carpeta de trabajo donde se guardan los productos intermedios (parquet, npz, csv)
FN_RAW plantilla de los archivos anuales de flow_network con FIPS; "{}" se reemplaza por el anio
DOWN   carpeta con las descargas diarias de Cuebiq (subcarpetas flow_network, total_flows, cmi, relocation)
"""
import os

BASE = os.path.expanduser(os.environ.get("CUEBIQ_BASE", "~/cuebiq_ny/"))
FN_RAW = os.environ.get("CUEBIQ_FN_RAW", "/ruta/a/flow_networks/fn_{}")
DOWN = os.environ.get("CUEBIQ_DOWN", "/ruta/a/cuebiq_downAllData")

try:
    from config_local import *  # noqa: F401,F403
except ImportError:
    pass

if not BASE.endswith("/"):
    BASE += "/"
