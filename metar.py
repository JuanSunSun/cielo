"""METAR de aeropuertos cercanos (El Tepual, Osorno, Castro, Bariloche): nubosidad observada, como segunda verdad-terreno.

En cada pasada de registro.py se piden los METAR de las últimas 3 h a la API pública de aviationweather.gov y se
guardan los nuevos en `metar/ICAO/AAAA-MM.csv` (rama `datos`), con lo que vio el satélite en ese momento sobre el
aeropuerto, en un círculo de 10 km y otro de 25 km, con la misma rejilla de Cielo. Así se puede comparar el satélite
con una observación independiente desde el primer día, y más adelante usarla para entrenar.

Columnas: t_obs (UTC), metar (texto original), cubierta (SKC/FEW/SCT/BKN/OVC/VV, la mayor de las capas),
octas (estimación de la nubosidad total a partir de esa cubierta), fraccion (octas/8), base_ft (capa más baja),
techo_ft (primera capa BKN/OVC/VV), cb (1 si hay CB o TCU), cavok, auto, visib_m, temp_c, rocio_c,
sat10 y sat25 (fracción de nube del satélite en 10 y 25 km), sat_t (cuadro usado).

Ojo: CAVOK y NSC dicen que no hay nubes por debajo de 5000 ft ni CB, no que el cielo esté despejado (puede haber
nube media o alta): esas medidas de nubes se anulan (como pidió Juan el 28 dic 2026): `octas` vacío y `nubes_valida` 0.
`nubes_valida` es 1 solo cuando hay octas; el resto de la fila (temperatura, rocío, visibilidad) se conserva. NCD («el sensor automático no
detecta nubes») cuenta como 0 octas, como pidió Juan el 28 dic 2026; `cubierta` sigue diciendo NCD para distinguirlo. Un METAR automático (AUTO) puede no ver nubes altas. Las octas salen de la mayor
capa (FEW 1,5 · SCT 3,5 · BKN 6 · OVC 8): es una estimación de la nubosidad total, no una medida directa.

Uso desde registro.py (si falla, el registro sigue sin él).  Prueba: python tests/test_metar.py
"""
import csv
import os
import re
from datetime import datetime, timedelta, timezone

from registro import TOL_ETIQUETA_MIN, fraccion_disco, redondea, t_de

ESTACIONES = {
    "SCTE": {"nombre": "Puerto Montt El Tepual", "lat": -41.43889, "lon": -73.09395},   # ~16 km al SO de casa
    "SCJO": {"nombre": "Osorno Cañal Bajo", "lat": -40.61444, "lon": -73.0575},         # ~78 km al N (ficha DMC 400009)
    "SCPQ": {"nombre": "Castro Mocopulli", "lat": -42.34028, "lon": -73.71556},         # ~129 km al SSO; automática, de noche suele dar NCD
    "SAZS": {"nombre": "San Carlos de Bariloche", "lat": -41.15117, "lon": -71.15754},  # ~154 km al E, al otro lado de los Andes
}
URL = "https://aviationweather.gov/api/data/metar"
OCTAS = {"SKC": 0, "CLR": 0, "NCD": 0, "FEW": 1.5, "SCT": 3.5, "BKN": 6, "OVC": 8, "VV": 8}
ORDEN = ["SKC", "CLR", "NCD", "FEW", "SCT", "BKN", "OVC", "VV"]
COLUMNAS = ["t_obs", "metar", "cubierta", "octas", "fraccion", "nubes_valida", "base_ft", "techo_ft", "cb", "cavok",
            "auto", "visib_m", "temp_c", "rocio_c", "sat10", "sat25", "sat_t"]


def interpretar(texto, ahora):
    """Un METAR en texto → dict con las columnas (sin las del satélite), o None si no se entiende."""
    texto = " ".join(texto.split())
    m = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", texto)
    if not m:
        return None
    dia, hh, mm = map(int, m.groups())
    t = None
    for meses in (0, 1):  # el día puede ser del mes anterior
        base = (ahora.replace(day=1) - timedelta(days=1)).replace(day=1) if meses else ahora.replace(day=1)
        try:
            c = base.replace(day=dia, hour=hh, minute=mm, second=0, microsecond=0)
        except ValueError:
            continue
        if c <= ahora + timedelta(minutes=30):
            t = c
            break
    if t is None:
        return None
    cuerpo = texto.split(" RMK")[0]
    cuerpo = re.split(r"\b(NOSIG|BECMG|TEMPO)\b", cuerpo)[0]
    capas = re.findall(r"\b(FEW|SCT|BKN|OVC)(\d{3}|///)(CB|TCU|///)?\b", cuerpo)
    vv = re.search(r"\bVV(\d{3}|///)\b", cuerpo)
    cavok = bool(re.search(r"\bCAVOK\b", cuerpo))
    sin = re.search(r"\b(SKC|CLR|NCD|NSC)\b", cuerpo)
    cubierta, octas, base, techo = None, None, None, None
    pies = lambda s: None if s == "///" else int(s) * 100
    if capas:
        cubierta = max((c[0] for c in capas), key=ORDEN.index)
        base = min((pies(c[1]) for c in capas if pies(c[1]) is not None), default=None)
        techos = [pies(c[1]) for c in capas if c[0] in ("BKN", "OVC") and pies(c[1]) is not None]
        techo = min(techos) if techos else None
    if vv:
        cubierta = "VV"; techo = pies(vv.group(1)) if techo is None else min(techo, pies(vv.group(1)) or techo)
    if cubierta:
        octas = OCTAS[cubierta]
    elif sin and sin.group(1) in ("SKC", "CLR", "NCD"):  # NCD («sin nubes detectadas») cuenta como 0 octas
        cubierta, octas = sin.group(1), 0
    elif cavok:
        cubierta = "CAVOK"
    elif sin:
        cubierta = sin.group(1)
    vis = re.search(r"\s(\d{4})(?:NDV)?\s", " " + cuerpo + " ")
    tt = re.search(r"\b(M?\d{2})/(M?\d{2})?\b", cuerpo)
    grados = lambda s: None if not s else (-int(s[1:]) if s.startswith("M") else int(s))
    return {"t_obs": t.strftime("%Y-%m-%dT%H:%MZ"), "metar": texto, "cubierta": cubierta, "octas": octas,
            "fraccion": None if octas is None else round(octas / 8, 3), "nubes_valida": int(octas is not None),
            "base_ft": base, "techo_ft": techo,
            "cb": int(any(c[2] in ("CB", "TCU") for c in capas)), "cavok": int(cavok), "auto": int(" AUTO " in f" {cuerpo} "),
            "visib_m": 10000 if cavok else (int(vis.group(1)) if vis else None),
            "temp_c": grados(tt.group(1)) if tt else None, "rocio_c": grados(tt.group(2)) if tt else None}


def pedir(icao, horas=3):
    import requests
    r = requests.get(URL, params={"ids": icao, "format": "raw", "hours": horas}, timeout=30,
                     headers={"User-Agent": "cielo-registro"})
    r.raise_for_status()
    return [l.strip() for l in r.text.splitlines() if l.strip()]


def satelite(meta, cuadros, lat, lon, t):
    """Fracción de nube del satélite sobre (lat, lon) en 10 y 25 km, en el cuadro más cercano a t."""
    mejor = None
    for c in meta["cuadros"]:
        dif = abs((t_de(c["t"]) - t).total_seconds()) / 60
        if mejor is None or dif < mejor[0]:
            mejor = (dif, c["t"])
    if mejor is None or mejor[0] > TOL_ETIQUETA_MIN or mejor[1] not in cuadros:
        return None, None, None
    g, G = cuadros[mejor[1]], meta["rejilla"]
    return (redondea(fraccion_disco(g, G, lat, lon, 10.0)[0], 3), redondea(fraccion_disco(g, G, lat, lon, 25.0)[0], 3),
            mejor[1])


def corregir_ncd(d):
    """Pone al día los CSV guardados con reglas anteriores: NCD = 0 octas, CAVOK/NSC anulados (sin octas) y la columna
    nubes_valida. Reescribe solo los archivos que lo necesiten. Devuelve cuántas filas cambió."""
    n = 0
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not f.endswith(".csv"):
            continue
        ruta = os.path.join(d, f)
        with open(ruta, newline="", encoding="utf-8") as fh:
            filas = list(csv.DictReader(fh))
        with open(ruta, newline="", encoding="utf-8") as fh:
            cabecera = next(csv.reader(fh), [])
        malas = []
        for r in filas:
            antes = dict(r)
            if r.get("cubierta") == "NCD" and r.get("octas") in ("", None):
                r["octas"], r["fraccion"] = 0, 0.0
            if r.get("cubierta") in ("CAVOK", "NSC"):
                r["octas"], r["fraccion"] = "", ""
            r["nubes_valida"] = int(str(r.get("octas", "")) not in ("", "None"))
            if {k: str(v) for k, v in r.items()} != {k: str(v) for k, v in antes.items()}:
                malas.append(r)
        if not malas and cabecera == COLUMNAS:
            continue
        tmp = ruta + ".tmp"
        with open(tmp, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLUMNAS, extrasaction="ignore")
            w.writeheader(); w.writerows(filas)
        os.replace(tmp, ruta)
        n += len(malas)
    return n


def registrar_metar(meta, cuadros, dir_datos, lineas_por_estacion=None, ahora=None):
    """Guarda los METAR nuevos. lineas_por_estacion: {icao: [texto, ...]} para pruebas; si falta, se piden a la API."""
    ahora = ahora or datetime.now(timezone.utc)
    res = {}
    for icao, est in ESTACIONES.items():
        try:
            lineas = (lineas_por_estacion or {}).get(icao) if lineas_por_estacion is not None else pedir(icao)
        except Exception as e:  # noqa: BLE001  una estación caída no para las demás
            res[icao] = {"error": repr(e)[:200]}
            continue
        d = os.path.join(dir_datos, "metar", icao)
        os.makedirs(d, exist_ok=True)
        corregidos = corregir_ncd(d)  # antes de añadir, para que las filas nuevas caigan en archivos ya al día
        nuevos = 0
        for texto in lineas or []:
            f = interpretar(texto, ahora)
            if not f:
                continue
            ruta = os.path.join(d, f["t_obs"][:7] + ".csv")
            vistos = set()
            if os.path.exists(ruta):
                with open(ruta, newline="", encoding="utf-8") as fh:
                    vistos = {(r["t_obs"], r["metar"]) for r in csv.DictReader(fh)}
            if (f["t_obs"], f["metar"]) in vistos:
                continue
            f["sat10"], f["sat25"], f["sat_t"] = satelite(meta, cuadros, est["lat"], est["lon"], t_de(f["t_obs"]))
            nuevo = not os.path.exists(ruta)
            with open(ruta, "a", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, COLUMNAS)
                if nuevo:
                    w.writeheader()
                w.writerow(f)
            nuevos += 1
        res[icao] = {"lineas": len(lineas or []), "nuevos": nuevos, "corregidos": corregidos}
    return res
