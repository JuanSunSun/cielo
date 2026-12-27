"""Verdad-terreno local: la cámara all-sky de casa (Puerto Varas) como etiqueta para aprender el error de Cielo.

Cada pasada de registro.py (una cada ~15 min, como el mapa) guarda, para el punto de la cámara, lo que sabía el
pronóstico por advección (mismas columnas que el registro general) y, cuando hay datos, rellena:
  · osat1..osat3  lo que vio el satélite 1, 2 y 3 h después (como el registro general)
  · ocam0..ocam3  lo que vio la all-sky en ese momento y 1, 2 y 3 h después (fracción de nube 0–1)
  · hum, spread   humedad y diferencia temperatura − rocío de la estación de la cabaña en el momento t

Los datos de la cámara los sube el NAS a la rama `allsky` del repositorio: un CSV por día,
`allsky/AAAA-MM-DD.csv`, con estas columnas (las que falten se toman como vacías):
    ts_utc      2026-12-24T03:15:00Z
    nube_frac   0–1, fracción de cielo cubierto en el círculo útil de la foto
    valida      1 si la medida es fiable (cúpula sin gotas ni empañada, exposición correcta), 0 si no
    modo        dia | noche | crepusculo
    hum_pct, temp_c, rocio_c, viento_kmh   estación de la cabaña (opcionales)

Como la cámara puede llegar con retraso, las etiquetas se rellenan durante 7 días.
Archivo: `sitio/registro.jsonl.gz` (una fila por pasada del mapa, ~96 al día, unas decenas de KB; tope 5 MB).

Uso desde registro.py:  python registro.py --sitio URL --datos DIR --allsky DIR_RAMA_ALLSKY
"""
import bisect
import csv
import gzip
import json
import math
import os
from datetime import timedelta

from registro import (HORIZONTES_H, TOL_ETIQUETA_MIN, caracteristicas, observado, redondea,
                      s_de, t_de)

SITIO = {"nombre": "Puerto Varas (all-sky)", "lat": -41.3142, "lon": -72.9854}
TOL_CAMARA_MIN = 10          # una foto vale para el instante objetivo si está a menos de esto
INTERVALO_SITIO_MIN = 12     # el punto de casa se registra en cada pasada del mapa (~15 min), no una vez por hora
DIAS_RELLENO = 7             # las etiquetas de la cámara se pueden rellenar durante estos días
MAX_BYTES = 5 * 1024 * 1024


def _f(x):
    try:
        v = float(x)
        return None if math.isnan(v) else v
    except (TypeError, ValueError):
        return None


def leer_allsky(dir_allsky, desde, hasta):
    """Medidas válidas de la cámara entre dos instantes: lista ordenada de (t, fila)."""
    out = []
    if not dir_allsky:
        return out
    base = os.path.join(dir_allsky, "allsky")
    if not os.path.isdir(base):
        base = dir_allsky
    d = desde.date()
    while d <= hasta.date():
        ruta = os.path.join(base, f"{d:%Y-%m-%d}.csv")
        if os.path.exists(ruta):
            with open(ruta, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    try:
                        t = t_de(r["ts_utc"][:16] + "Z")
                    except (KeyError, ValueError):
                        continue
                    if not desde <= t <= hasta:
                        continue
                    if str(r.get("valida", "1")).strip() not in ("1", "true", "True"):
                        continue
                    if _f(r.get("nube_frac")) is None:
                        continue
                    out.append((t, r))
        d += timedelta(days=1)
    out.sort(key=lambda x: x[0])
    return out


def cercana(medidas, t, tol_min=TOL_CAMARA_MIN, ts=None):
    """Medida más próxima a t (a menos de tol_min). medidas va ordenada por tiempo; ts son sus tiempos (opcional)."""
    if not medidas:
        return None
    ts = ts if ts is not None else [m[0] for m in medidas]
    i = bisect.bisect_left(ts, t)
    mejor = None
    for j in (i - 1, i):
        if 0 <= j < len(medidas):
            dif = abs((ts[j] - t).total_seconds()) / 60
            if dif <= tol_min and (mejor is None or dif < mejor[0]):
                mejor = (dif, medidas[j][1])
    return mejor[1] if mejor else None


def leer(ruta):
    if not os.path.exists(ruta):
        return []
    with gzip.open(ruta, "rt", encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def escribir(ruta, filas):
    while len(filas) > 1:
        tmp = ruta + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as fh:
            for f in filas:
                fh.write(json.dumps(f, separators=(",", ":")) + "\n")
        if os.path.getsize(tmp) <= MAX_BYTES:
            os.replace(tmp, ruta)
            return
        filas = filas[len(filas) // 10 or 1:]
    with gzip.open(ruta, "wt", encoding="utf-8") as fh:
        for f in filas:
            fh.write(json.dumps(f, separators=(",", ":")) + "\n")


def registrar_sitio(meta, cuadros, dir_datos, dir_allsky):
    """Añade una pasada para el punto de la cámara y rellena etiquetas. Devuelve un resumen (dict)."""
    dir_s = os.path.join(dir_datos, "sitio")
    os.makedirs(dir_s, exist_ok=True)
    ruta = os.path.join(dir_s, "registro.jsonl.gz")
    filas = leer(ruta)
    t0 = t_de(meta["cuadros"][-1]["t"])
    pts = [(SITIO["lat"], SITIO["lon"])]
    medidas = leer_allsky(dir_allsky, t0 - timedelta(days=DIAS_RELLENO, hours=1), t0 + timedelta(hours=1))
    ts = [m[0] for m in medidas]
    res = {"t0": s_de(t0), "nueva": False, "et_satelite": 0, "et_camara": 0, "medidas_camara": len(medidas)}

    for fila in filas:
        tf = t_de(fila["t"])
        if (t0 - tf).days > DIAS_RELLENO:
            continue
        for h in HORIZONTES_H:
            k = f"osat{h}"
            obj = tf + timedelta(hours=h)
            if fila.get(k) is None and obj <= t0 + timedelta(minutes=TOL_ETIQUETA_MIN):
                o = observado(meta, cuadros, pts, obj)
                if o is not None and o[0] is not None:
                    fila[k] = o[0]; res["et_satelite"] += 1
        for h in (0,) + tuple(HORIZONTES_H):
            k = f"ocam{h}"
            if fila.get(k) is None:
                r = cercana(medidas, tf + timedelta(hours=h), ts=ts)
                if r is not None:
                    fila[k] = redondea(_f(r["nube_frac"]), 3); res["et_camara"] += 1
                    if h == 0:
                        fila["modo"] = r.get("modo") or None
        if fila.get("hum") is None:
            r = cercana(medidas, tf, ts=ts)
            if r is not None:
                hum, temp, rocio = _f(r.get("hum_pct")), _f(r.get("temp_c")), _f(r.get("rocio_c"))
                fila["hum"] = redondea(hum, 1)
                fila["spread"] = redondea(temp - rocio, 1) if temp is not None and rocio is not None else None

    ult = filas[-1]["t"] if filas else None
    if ult is None or (t0 - t_de(ult)).total_seconds() / 60 >= INTERVALO_SITIO_MIN:
        cols = caracteristicas(meta, cuadros, pts)
        fila = {"t": s_de(t0), **{k: v[0] for k, v in cols.items()},
                "osat1": None, "osat2": None, "osat3": None,
                "ocam0": None, "ocam1": None, "ocam2": None, "ocam3": None, "hum": None, "spread": None}
        r = cercana(medidas, t0, ts=ts)
        if r is not None:
            fila["ocam0"] = redondea(_f(r["nube_frac"]), 3); fila["modo"] = r.get("modo") or None
            hum, temp, rocio = _f(r.get("hum_pct")), _f(r.get("temp_c")), _f(r.get("rocio_c"))
            fila["hum"] = redondea(hum, 1)
            fila["spread"] = redondea(temp - rocio, 1) if temp is not None and rocio is not None else None
        filas.append(fila)
        res["nueva"] = True

    escribir(ruta, filas)
    res["filas"] = len(filas)
    res["con_camara"] = sum(f.get("ocam0") is not None for f in filas)
    return res
