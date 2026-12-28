"""Corrección local de Cielo para el punto de la cámara all-sky (Puerto Varas).

Lee `sitio/registro.jsonl.gz` (lo escribe sitio.py) y hace dos cosas:

1. Informe satélite frente a cámara: con qué frecuencia el satélite y la all-sky coinciden en el mismo
   instante (despejado / nublado), de día y de noche. Sirve para ver dónde se equivoca el satélite en casa
   (cirro fino, niebla nocturna, paralaje).
2. Para cada horizonte (+1, +2, +3 h) ajusta una regresión logística que estima la probabilidad de que la
   cámara vea el cielo nublado (> 50 %) o despejado (≤ 10 %), usando lo que sabía el pronóstico, lo que ve la
   cámara ahora y la estación de la cabaña. La compara en un tramo final de días no vistos con climatología,
   persistencia de la cámara y advección (las dos recalibradas). Solo escribe `modelo_sitio.json` si hay datos
   suficientes y mejora a la mejor de esas referencias en un 5 % de Brier o más.

Uso: python entrenar_sitio.py --registro datos/sitio/registro.jsonl.gz --salida datos
"""
import argparse
import gzip
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from registro import elev_solar, t_de  # noqa: E402
from sitio import SITIO  # noqa: E402

HORIZONTES = (1, 2, 3)
MIN_DIAS = 14
MIN_FILAS = 300
FRAC_PRUEBA = 0.25
MEJORA_MIN = 0.05
OBJETIVOS = {"nublado": lambda o: o > 0.5, "despejado": lambda o: o <= 0.10}
NOMBRES = ["cam0", "f0", "a", "cambio", "vel", "disp", "coh", "cerca", "sol", "hum", "spread"]


def leer(ruta):
    if not os.path.exists(ruta):
        return []
    with gzip.open(ruta, "rt", encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def num(x, defecto=np.nan):
    return defecto if x is None else float(x)


def construir(filas, h):
    hum_med = np.nanmedian([num(f.get("hum")) for f in filas] + [85.0])
    spr_med = np.nanmedian([num(f.get("spread")) for f in filas] + [2.0])
    X, O, T = [], [], []
    for f in filas:
        o, cam0, f0, a = f.get(f"ocam{h}"), f.get("ocam0"), f.get("f0"), f.get(f"a{h}")
        if None in (o, cam0, f0, a) or f.get("u") is None:
            continue
        vel = float(np.hypot(f["u"], f["v"]))
        sol = elev_solar(SITIO["lat"], SITIO["lon"], t_de(f["t"]) + timedelta(hours=h))
        X.append([cam0, f0, a, a - f0, vel, num(f.get("d"), 20.0), num(f.get("k"), 0.0),
                  min(num(f.get("c"), 200.0), 200.0), sol,
                  num(f.get("hum"), hum_med), num(f.get("spread"), spr_med)])
        O.append(o); T.append(f["t"])
    return np.array(X, float).reshape(-1, len(NOMBRES)), np.array(O, float), np.array(T)


def brier(p, y):
    return float(np.mean((p - y) ** 2))


def informe_coincidencia(filas, informe):
    pares = [(f["f0"], f["ocam0"], f.get("modo") or "?") for f in filas
             if f.get("f0") is not None and f.get("ocam0") is not None]
    informe.append(f"Satélite frente a cámara en el mismo instante: {len(pares)} pares")
    if not pares:
        return
    for modo in sorted({p[2] for p in pares}) + ["todos"]:
        sub = [p for p in pares if modo == "todos" or p[2] == modo]
        s = np.array([p[0] for p in sub]); c = np.array([p[1] for p in sub])
        sd, sn, cd, cn = s <= 0.1, s > 0.5, c <= 0.1, c > 0.5
        informe.append(
            f"   {modo:10s} n={len(sub):4d}  error medio {np.mean(np.abs(s - c))*100:5.1f} %  "
            f"satélite despejado y cámara nublada: {int((sd & cn).sum())}  "
            f"satélite nublado y cámara despejada: {int((sn & cd).sum())}")


def main(argv=None):
    from sklearn.linear_model import LogisticRegression
    ap = argparse.ArgumentParser()
    ap.add_argument("--registro", default="datos/sitio/registro.jsonl.gz")
    ap.add_argument("--salida", default="datos")
    ap.add_argument("--forzar", action="store_true", help="ignora los mínimos de datos (solo para pruebas)")
    a = ap.parse_args(argv)
    filas = leer(a.registro)
    dias = sorted({f["t"][:10] for f in filas if f.get("ocam0") is not None})
    informe = [f"Sitio: {SITIO['nombre']} ({SITIO['lat']}, {SITIO['lon']})",
               f"Registro: {len(filas)} pasadas; {len(dias)} días con datos de la cámara"]
    informe_coincidencia(filas, informe)
    metricas = {"version": 1, "sitio": SITIO, "entrenado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
                "pasadas": len(filas), "dias_con_camara": len(dias), "minimos": {"dias": MIN_DIAS, "muestras": MIN_FILAS},
                "horizontes": {}}
    modelo = {"version": 1, "sitio": SITIO, "entrenado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
              "caracteristicas": NOMBRES, "horizontes": {}}
    for h in HORIZONTES:
        X, O, T = construir(filas, h)
        informe.append("")
        metricas["horizontes"][str(h)] = {"muestras": int(len(O)), "objetivos": {}}
        if (len(O) < MIN_FILAS or len(dias) < MIN_DIAS) and not a.forzar:
            informe.append(f"+{h} h: {len(O)} muestras y {len(dias)} días; hacen falta {MIN_FILAS} y {MIN_DIAS}. Sin entrenar.")
            continue
        corte = sorted(set(T))[int(len(set(T)) * (1 - FRAC_PRUEBA))]
        ent, pru = T < corte, T >= corte
        if ent.sum() < 50 or pru.sum() < 20:
            informe.append(f"+{h} h: pocos datos para partir en entrenamiento y prueba")
            continue
        media = X[ent].mean(0); desv = X[ent].std(0) + 1e-9
        Z = (X - media) / desv
        buenos = {}
        informe.append(f"+{h} h  ({int(ent.sum())} entrenamiento / {int(pru.sum())} prueba)")
        for nombre, fobj in OBJETIVOS.items():
            y = fobj(O).astype(int)
            if y[ent].min() == y[ent].max():
                informe.append(f"   {nombre}: sin casos de las dos clases en el entrenamiento")
                continue

            def una(col):
                m1 = LogisticRegression(C=10.0, max_iter=300).fit(X[ent][:, [col]], y[ent])
                return m1.predict_proba(X[pru][:, [col]])[:, 1]
            ref = {"climatología": np.full(pru.sum(), y[ent].mean()), "persistencia cámara": una(0), "advección": una(2)}
            lr = LogisticRegression(C=1.0, max_iter=500).fit(Z[ent], y[ent])
            p = lr.predict_proba(Z[pru])[:, 1]
            b = {k: brier(v, y[pru]) for k, v in ref.items()}; b["logística"] = brier(p, y[pru])
            mejor_ref = min(b[k] for k in ref)
            mejora = 1 - b["logística"] / mejor_ref if mejor_ref > 0 else 0.0
            metricas["horizontes"][str(h)]["objetivos"][nombre] = {"brier": b, "mejora": float(mejora),
                                                                   "publicado": bool(mejora >= MEJORA_MIN)}
            informe.append("   " + f"{nombre:9s} Brier: " + "   ".join(f"{k} {v:.4f}" for k, v in b.items())
                           + f"   → mejora vs la mejor referencia {mejora*100:+.1f} %")
            if mejora >= MEJORA_MIN:
                buenos[nombre] = {"intercepto": float(lr.intercept_[0]), "coef": [float(c) for c in lr.coef_[0]],
                                  "mejora": float(mejora)}
            else:
                informe.append(f"   {nombre}: mejora < {MEJORA_MIN*100:.0f} %, no se publica")
        if buenos:
            modelo["horizontes"][str(h)] = {"media": [float(x) for x in media], "desv": [float(x) for x in desv], **buenos}
    texto = "\n".join(informe)
    print(texto)
    os.makedirs(a.salida, exist_ok=True)
    open(os.path.join(a.salida, "informe_sitio.txt"), "w", encoding="utf-8").write(texto + "\n")
    json.dump(metricas, open(os.path.join(a.salida, "metricas_sitio.json"), "w", encoding="utf-8"), ensure_ascii=False,
              separators=(",", ":"))
    ruta = os.path.join(a.salida, "modelo_sitio.json")
    if modelo["horizontes"]:
        json.dump(modelo, open(ruta, "w"), separators=(",", ":"))
        print("→ modelo_sitio.json escrito")
    elif os.path.exists(ruta):
        print("→ se conserva el modelo_sitio.json anterior")
    return 0


if __name__ == "__main__":
    sys.exit(main())
