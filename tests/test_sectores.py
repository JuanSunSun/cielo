"""Prueba de la nube por sectores (sin red): geometría de registro.fraccion_sector y entrenamiento con y sin sectores,
también con el relleno de pasadas antiguas. Uso: python tests/test_sectores.py"""
import gzip, json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import registro as R, entrenar as E  # noqa: E402
fallos = []
# geometría: nube solo al oeste del punto → so ≈ 1, se = 0
G = {"lat_max": -40.0, "lat_min": -43.0, "lon_min": -75.0, "lon_max": -71.0, "paso": 0.02}
G["filas"] = int(round((G["lat_max"] - G["lat_min"]) / G["paso"])); G["cols"] = int(round((G["lon_max"] - G["lon_min"]) / G["paso"]))
g = np.ones((G["filas"], G["cols"]), np.uint8)
c_casa = int((-73.0 - G["lon_min"]) / G["paso"])
g[:, :c_casa] = 4
so = R.fraccion_sector(g, G, -41.5, -73.0, *R.SECTORES["so"]); se = R.fraccion_sector(g, G, -41.5, -73.0, *R.SECTORES["se"])
if not (so > 0.95 and se == 0.0):
    fallos.append(f"geometría: so={so} se={se}")
if R.fraccion_sector(g, G, -30.0, -73.0, 0, 360) is not None:
    fallos.append("fuera de la rejilla debería dar None")
# entrenamiento: la nube futura depende de la nube al oeste
rng = np.random.default_rng(5)
Gp = dict(lat_max=-17.5, lat_min=-56.0, lon_min=-76.0, lon_max=-64.0)
pts = R.puntos(Gp); n = len(pts)
def registro_sintetico(con_so):
    tmp = tempfile.mkdtemp(); reg = os.path.join(tmp, "registro"); os.makedirs(reg)
    json.dump(pts, open(os.path.join(reg, "puntos.json"), "w"))
    t = datetime(2026, 10, 1, 0, 20, tzinfo=timezone.utc); dias, relleno = {}, []
    for i in range(24 * 7):
        f0 = rng.uniform(0, 1, n); oeste = rng.uniform(0, 1, n); este = rng.uniform(0, 1, n); vel = rng.gamma(2, 8, n)
        fila = {"t": R.s_de(t), "f0": f0.round(3).tolist(), "u": (vel * .8).round(1).tolist(), "v": (vel * .2).round(1).tolist(),
                "d": [5.0] * n, "k": [0.5] * n, "c": [50.0] * n}
        for h in (1, 2, 3):
            a = np.clip(f0 + rng.normal(0, .2, n), 0, 1)
            o = np.clip(.3 * a + .6 * oeste + rng.normal(0, .1, n), 0, 1)
            fila[f"a{h}"] = a.round(3).tolist(); fila[f"o{h}"] = o.round(3).tolist()
        if con_so:
            fila["so"], fila["se"] = oeste.round(3).tolist(), este.round(3).tolist()
        relleno.append({"t": fila["t"], "so": oeste.round(3).tolist(), "se": este.round(3).tolist()})
        dias.setdefault(f"{t:%Y-%m-%d}", []).append(fila); t += timedelta(hours=1)
    for d, filas in dias.items():
        R.escribir_dia(os.path.join(reg, d + ".jsonl.gz"), filas)
    ruta_r = os.path.join(tmp, "relleno.jsonl.gz")
    with gzip.open(ruta_r, "wt") as fh:
        for r in relleno: fh.write(json.dumps(r) + "\n")
    return tmp, reg, ruta_r
for caso, con_so, usar_relleno, version in (("sin sectores", False, False, 1), ("con sectores", True, False, 2),
                                            ("con relleno", False, True, 2)):
    tmp, reg, ruta_r = registro_sintetico(con_so)
    args = ["--registro", reg, "--salida", os.path.join(tmp, "out")] + (["--sectores", ruta_r] if usar_relleno else [])
    E.main(args)
    mt = json.load(open(os.path.join(tmp, "out", "metricas.json")))
    nv = 13 if version == 2 else 11
    cf = mt["horizontes"]["1"]["objetivos"]["nublado"]["coef"]
    ok = mt["modelo_version"] == version and len(mt["caracteristicas"]) == nv and len(cf) == nv
    if version == 2:  # con la nube al oeste el modelo se publica y su peso es mucho mayor que el del este
        ruta_m = os.path.join(tmp, "out", "modelo.json")
        m = json.load(open(ruta_m)) if os.path.exists(ruta_m) else {}
        ok = ok and m.get("version") == 2 and abs(cf[11]) > 3 * abs(cf[12])
    if not ok:
        fallos.append(f"{caso}: {mt.get('modelo_version')} {len(mt.get('caracteristicas', []))} variables, coef {cf[-2:]}")
print("\n".join(fallos) if fallos else "OK")
sys.exit(1 if fallos else 0)
