"""La corrección que calcula la app (JavaScript) debe coincidir con la del entrenador (Python).
Uso: python tests/test_paridad_modelo.py   (necesita node)"""
import json, math, os, subprocess, sys
import numpy as np
RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RAIZ)
from registro import caracteristicas, elev_solar, t_de  # noqa: E402
from datetime import timedelta

html = open(os.path.join(RAIZ, "app", "index.html"), encoding="utf-8").read()


def trozo(ini, fin):
    a = html.index(ini)
    return html[a:html.index(fin, a)]


js = "\n".join([trozo("function analizar(g,", "const veredicto"), trozo("function vectorLocal(", "const HORIZONTE_MIN"),
                trozo("function elevSolar(", "function dibujarDisco"), trozo("const URL_CORRECCION", "/* FIN-CORRECCION")])
G = {"lat_max": -39.0, "lat_min": -44.0, "lon_min": -76.0, "lon_max": -70.0, "paso": 0.02, "filas": 250, "cols": 300}
rng = np.random.default_rng(7)
media = [0.6, 0.6, 0, 5, 0, 3, 0.8, 10, 10, -36, 70, 0.6, 0.6]
desv = [0.4, 0.4, 0.13, 8, 2.5, 4, 0.3, 20, 36, 11, 3.4, 0.4, 0.4]
def hacer_modelo(version):
    nv = 11 if version == 1 else 13
    return {"version": version, "horizontes": {str(h): {"media": media[:nv], "desv": desv[:nv], **{q: {
        "intercepto": float(rng.normal()), "coef": [float(c) for c in rng.normal(0, .5, nv)]}
        for q in ("despejado", "nublado")}} for h in (1, 2, 3)}}
peor, n = 0.0, 0
for caso in range(16):
    modelo = hacer_modelo(1 if caso % 2 else 2)
    bloques = rng.choice([0, 1, 1, 3, 4, 6], size=(25, 30)).astype(np.uint8)
    g = np.repeat(np.repeat(bloques, 10, 0), 10, 1)
    if caso == 0:
        g = np.ones_like(g)  # cielo despejado: sin nube cercana
    vecs = [{"lat": float(rng.uniform(-44, -39)), "lon": float(rng.uniform(-76, -70)), "u": round(float(rng.normal(15, 10)), 1),
             "v": round(float(rng.normal(0, 8)), 1), "c": float(rng.uniform(.2, 1)), "k": int(rng.integers(0, 2))}
            for _ in range(12 if caso % 4 else 1)]
    t = f"2026-12-15T{(caso * 2) % 24:02d}:00Z"
    meta = {"rejilla": G, "cuadros": [{"t": t, "f": "x"}], "movimiento": {"vectores": vecs, "global": {"u": 10, "v": 2}}}
    pts = [(-41.5, -73.5), (-40.5, -72.5), (-42.5, -74.5)]
    cols = caracteristicas(meta, {t: g}, pts)
    for i, (lat, lon) in enumerate(pts):
        prog = js + f"""
const NUBE=new Set([3,4,5,6]), estado={{meta:{json.dumps(meta)}, cuadros:{json.dumps(meta['cuadros'])}, cache:new Map([["x",Uint8Array.from({json.dumps(g.ravel().tolist())})]])}};
const fechaCuadro=c=>new Date(c.t.replace("Z",":00Z"));
console.log(JSON.stringify(correccion({json.dumps(modelo)},{lat},{lon})));"""
        res = json.loads(subprocess.run(["node", "-"], input=prog, capture_output=True, text=True, check=True).stdout)
        for p in res:
            h = p["h"]; H = modelo["horizontes"][str(h)]
            f0, a, u, v = cols["f0"][i], cols[f"a{h}"][i], cols["u"][i], cols["v"][i]
            vel = math.hypot(u, v)
            d = 20.0 if cols["d"][i] is None else cols["d"][i]
            k = 0.0 if cols["k"][i] is None else cols["k"][i]
            c = 200.0 if cols["c"][i] is None else cols["c"][i]
            sol = elev_solar(lat, lon, t_de(t) + timedelta(hours=h))
            x = [f0, a, a - f0, vel, vel * (a - f0), d, k, min(c, 200.0), sol, lat, abs(lon)]
            if modelo["version"] == 2:
                x += [cols["so"][i], cols["se"][i]]
            for q in ("despejado", "nublado"):
                z = H[q]["intercepto"] + sum(co * (xi - m) / s for co, xi, m, s in zip(H[q]["coef"], x, H["media"], H["desv"]))
                peor = max(peor, abs(1 / (1 + math.exp(-z)) - p[q])); n += 1
print(f"{n} probabilidades comparadas, diferencia máxima {peor:.5f}")
assert n > 150 and peor < 0.005
