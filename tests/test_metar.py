"""Prueba de metar.py sin red: interpreta METAR reales de El Tepual y de otros casos, y guarda sin duplicar.
Uso: python tests/test_metar.py"""
import csv, os, sys, tempfile
from datetime import datetime, timezone
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import metar as M  # noqa: E402

ahora = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)
fallos = []
def comprobar(texto, **esperado):
    f = M.interpretar(texto, ahora)
    for k, v in esperado.items():
        if f is None or f.get(k) != v:
            fallos.append(f"{texto!r}: {k} = {None if f is None else f.get(k)!r}, se esperaba {v!r}")

comprobar("METAR SCTE 071500Z 19013KT 9999 SCT010 OVC012 14/12 Q1017 NOSIG", t_obs="2026-12-07T15:00Z", cubierta="OVC",
          octas=8, fraccion=1.0, base_ft=1000, techo_ft=1200, visib_m=9999, temp_c=14, rocio_c=12, cavok=0)
comprobar("METAR SCTE 071400Z 27005KT CAVOK 18/09 Q1015 NOSIG", cubierta="CAVOK", octas=None, nubes_valida=0, cavok=1, visib_m=10000)
comprobar("SPECI SCTE 070930Z 00000KT 0300 FG VV001 08/08 Q1020", cubierta="VV", octas=8, techo_ft=100, visib_m=300)
comprobar("METAR SCTE 071200Z 24008KT 9999 FEW025 SCT040CB BKN080 M01/M03 Q1009", cubierta="BKN", octas=6, base_ft=2500,
          techo_ft=8000, cb=1, temp_c=-1, rocio_c=-3)
if M.interpretar("METAR SCTE 311800Z 18010KT 9999 FEW030 15/08 Q1012", ahora) is not None:  # 31: ni dic (futuro) ni nov
    fallos.append("un día 31 que no encaja debería dar None")
comprobar("METAR SCTE 301800Z 18010KT 9999 FEW030 15/08 Q1012", t_obs="2026-11-30T18:00Z", cubierta="FEW", octas=1.5)
comprobar("METAR SCTE 071300Z AUTO 20006KT 9999 NCD 16/10 Q1016", cubierta="NCD", octas=0, fraccion=0.0, nubes_valida=1, auto=1)
comprobar("METAR SCTE 071330Z 20006KT 9999 NSC 16/10 Q1016", cubierta="NSC", octas=None, nubes_valida=0)
comprobar("METAR SCTE 071100Z 20006KT 9999 BKN015 13/11 Q1016 BECMG SCT020", cubierta="BKN", octas=6)

# guardar con un satélite sintético: nube en todo el cuadro
G = {"lat_max": -40.0, "lat_min": -43.0, "lon_min": -74.5, "lon_max": -71.5, "paso": 0.02}
G["filas"] = int(round((G["lat_max"] - G["lat_min"]) / G["paso"])); G["cols"] = int(round((G["lon_max"] - G["lon_min"]) / G["paso"]))
meta = {"rejilla": G, "cuadros": [{"t": "2026-12-07T15:00Z", "f": ""}]}
cuadros = {"2026-12-07T15:00Z": np.full((G["filas"], G["cols"]), 4, np.uint8)}
d = tempfile.mkdtemp()
lineas = {"SCTE": ["METAR SCTE 071500Z 19013KT 9999 SCT010 OVC012 14/12 Q1017 NOSIG",
                   "METAR SCTE 071400Z 27005KT CAVOK 18/09 Q1015 NOSIG"]}
r1 = M.registrar_metar(meta, cuadros, d, lineas, ahora); r2 = M.registrar_metar(meta, cuadros, d, lineas, ahora)
filas = list(csv.DictReader(open(os.path.join(d, "metar", "SCTE", "2026-12.csv"))))
if r1["SCTE"]["nuevos"] != 2 or r2["SCTE"]["nuevos"] != 0 or len(filas) != 2:
    fallos.append(f"guardado: {r1} {r2} filas={len(filas)}")
f15 = [f for f in filas if f["t_obs"] == "2026-12-07T15:00Z"][0]
if f15["sat10"] != "1.0" or f15["sat25"] != "1.0":
    fallos.append(f"satélite en el aeropuerto: {f15['sat10']} {f15['sat25']}")
if [f for f in filas if f["t_obs"] == "2026-12-07T14:00Z"][0]["sat10"] != "":
    fallos.append("un METAR sin cuadro cercano no debería llevar satélite")
# archivo guardado con las columnas viejas (sin nubes_valida) y NCD sin octas: se pone al día antes de añadir
vieja = [c for c in M.COLUMNAS if c != "nubes_valida"]
d2 = tempfile.mkdtemp(); dm = os.path.join(d2, "metar", "SCTE"); os.makedirs(dm)
ruta = os.path.join(dm, "2026-12.csv")
with open(ruta, "w", newline="") as fh:
    w = csv.DictWriter(fh, vieja); w.writeheader()
    w.writerow({"t_obs": "2026-12-07T03:00Z", "metar": "METAR SCTE 070300Z AUTO 16005KT 9999 NCD 11/09 Q1015", "cubierta": "NCD"})
    w.writerow({"t_obs": "2026-12-07T04:00Z", "metar": "METAR SCTE 070400Z CAVOK 11/09 Q1015", "cubierta": "CAVOK"})
    w.writerow({"t_obs": "2026-12-07T05:00Z", "metar": "METAR SCTE 070500Z 9999 SCT020 11/09 Q1015", "cubierta": "SCT", "octas": 3.5, "fraccion": 0.438})
M.registrar_metar(meta, cuadros, d2, lineas, ahora)
f = list(csv.DictReader(open(ruta)))
cab = next(csv.reader(open(ruta)))
if cab != M.COLUMNAS or len(f) != 5:
    fallos.append(f"columnas o filas tras poner al día: {cab} {len(f)}")
porT = {r["t_obs"]: r for r in f}
if (porT["2026-12-07T03:00Z"]["octas"] != "0" or porT["2026-12-07T03:00Z"]["nubes_valida"] != "1"
        or porT["2026-12-07T04:00Z"]["octas"] != "" or porT["2026-12-07T04:00Z"]["nubes_valida"] != "0"
        or porT["2026-12-07T05:00Z"]["nubes_valida"] != "1" or porT["2026-12-07T15:00Z"]["sat10"] != "1.0"):
    fallos.append(f"puesta al día: {porT}")
print("\n".join(fallos) if fallos else "OK")
sys.exit(1 if fallos else 0)
