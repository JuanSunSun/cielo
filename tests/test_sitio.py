"""Prueba sintética de sitio.py y entrenar_sitio.py (no necesita red).
Simula 21 días de pasadas horarias sobre una rejilla pequeña con nubes que se mueven, y una cámara all-sky
cuyos CSV (formato de la rama allsky) llegan con 1–2 h de retraso. Comprueba que se rellenan las etiquetas del
satélite y de la cámara, que el informe sale y que el modelo local se entrena.
Uso: python tests/test_sitio.py"""
import csv, json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sitio as S, entrenar_sitio as E  # noqa: E402
from registro import s_de  # noqa: E402

rng = np.random.default_rng(1)
G = {"lat_max": -40.0, "lat_min": -43.0, "lon_min": -74.5, "lon_max": -71.5, "paso": 0.02}
G["filas"] = int(round((G["lat_max"] - G["lat_min"]) / G["paso"]))
G["cols"] = int(round((G["lon_max"] - G["lon_min"]) / G["paso"]))
yy, xx = np.mgrid[0:G["filas"], 0:G["cols"]]


def campo(t):
    """Nubes: bandas que se desplazan hacia el este a ~30 km/h, más ruido; códigos 1 (despejado) y 4 (nube)."""
    h = (t - T0).total_seconds() / 3600
    fase = (xx * 2.0 - h * 15.0) / 60.0 + yy / 90.0
    nube = (np.sin(fase) + 0.4 * np.sin(h / 7.0)) > 0.2
    return np.where(nube, 4, 1).astype(np.uint8)


T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
datos, allsky = tempfile.mkdtemp(), tempfile.mkdtemp()
os.makedirs(os.path.join(allsky, "allsky"))
dias = 21
for paso in range(dias * 24 * 4):           # una ejecución cada 15 min, como el mapa
    t = T0 + timedelta(minutes=15 * paso)
    cuadros_t = [t - timedelta(minutes=15 * i) for i in range(16, -1, -1)]
    meta = {"rejilla": G, "cuadros": [{"t": s_de(x), "f": ""} for x in cuadros_t],
            "movimiento": {"vectores": [{"lat": la, "lon": lo, "u": 30.0, "v": 0.0, "k": 1, "c": 1.0}
                                         for la in (-41.0, -41.6) for lo in (-73.3, -72.7)]}}
    if paso % 4:                            # el registro va como mucho una vez por hora: no hace falta probar cada 15 min
        continue
    cuadros = {s_de(x): campo(x) for x in cuadros_t}
    # la cámara: fracción del satélite en casa, con error (cirro que el satélite no ve), cada 5 min, llega con 2 h de retraso
    if paso % 4 == 0:
        for m in range(0, 60, 5):
            tm = t - timedelta(hours=2) + timedelta(minutes=m)
            g = campo(tm)
            r0 = int((G["lat_max"] - S.SITIO["lat"]) / G["paso"]); c0 = int((S.SITIO["lon"] - G["lon_min"]) / G["paso"])
            f = float((g[r0 - 4:r0 + 5, c0 - 6:c0 + 7] >= 3).mean())
            f = float(np.clip((0.7 if rng.random() < 0.15 else f) + rng.normal(0, 0.05), 0, 1))  # 15 %: cirro que el satélite no ve
            ruta = os.path.join(allsky, "allsky", f"{tm:%Y-%m-%d}.csv")
            nuevo = not os.path.exists(ruta)
            with open(ruta, "a", newline="") as fh:
                w = csv.writer(fh)
                if nuevo:
                    w.writerow(["ts_utc", "nube_frac", "valida", "modo", "hum_pct", "temp_c", "rocio_c"])
                w.writerow([tm.strftime("%Y-%m-%dT%H:%M:%SZ"), round(f, 3), 1 if rng.random() > 0.05 else 0,
                            "noche" if tm.hour < 9 or tm.hour > 23 else "dia", 80 + 10 * f, 12, 10])
    r = S.registrar_sitio(meta, cuadros, datos, allsky)

filas = S.leer(os.path.join(datos, "sitio", "registro.jsonl.gz"))
n = lambda k: sum(f.get(k) is not None for f in filas)
print(f"filas {len(filas)} | osat1 {n('osat1')} osat3 {n('osat3')} | ocam0 {n('ocam0')} ocam3 {n('ocam3')} | hum {n('hum')}")
print("tamaño", os.path.getsize(os.path.join(datos, "sitio", "registro.jsonl.gz")), "B")
E.main(["--registro", os.path.join(datos, "sitio", "registro.jsonl.gz"), "--salida", datos])
ok = (len(filas) >= dias * 24 - 2 and n("osat1") > 0.9 * len(filas) and n("ocam0") > 0.8 * len(filas)
      and n("ocam3") > 0.8 * len(filas) and os.path.exists(os.path.join(datos, "informe_sitio.txt")))
print("OK" if ok else "FALLO")
sys.exit(0 if ok else 1)
