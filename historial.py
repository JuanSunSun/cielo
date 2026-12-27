"""Historial del aprendizaje: guarda cada día lo que hoy se pierde al reescribir la rama `datos`.

Tras el entrenamiento diario copia modelo.json, modelo_sitio.json, metricas.json, metricas_sitio.json, informe.txt e
informe_sitio.txt (los que existan) a `historial/AAAA-MM-DD/`, y añade o sustituye la línea del día en
`historial/resumen.jsonl` (una por día: Brier y aciertos de cada horizonte y objetivo, si se publicó, y los pares del
modelo de casa). Tope de 20 MB: si se pasa, borra los días más antiguos (el resumen se conserva).

Uso: python historial.py --datos ../datos [--fecha AAAA-MM-DD]
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone

ARCHIVOS = ("modelo.json", "modelo_sitio.json", "metricas.json", "metricas_sitio.json", "informe.txt", "informe_sitio.txt")
MAX_BYTES = 20 * 1024 * 1024


def resumen(dir_datos, fecha):
    lin = {"fecha": fecha}
    p = os.path.join(dir_datos, "metricas.json")
    if os.path.exists(p):
        m = json.load(open(p, encoding="utf-8"))
        lin.update(entrenado=m.get("entrenado"), pasadas=m.get("pasadas"), dias=m.get("dias"), general={})
        for h, H in m.get("horizontes", {}).items():
            for n, o in H.get("objetivos", {}).items():
                lin["general"][f"{h}h_{n}"] = {
                    "n_prueba": H.get("n_prueba"), "publicado": o.get("publicado"),
                    "mejora": round(o.get("mejora_vs_advección", 0), 4),
                    "brier_adveccion": round(o["advección"]["brier"], 5), "brier_modelo": round(o["logística"]["brier"], 5),
                    "acierto_adveccion_cruda": round(o.get("advección_cruda", {}).get("acierto", float("nan")), 4),
                    "acierto_modelo": round(o["logística"].get("acierto", float("nan")), 4)}
    p = os.path.join(dir_datos, "metricas_sitio.json")
    if os.path.exists(p):
        m = json.load(open(p, encoding="utf-8"))
        lin["casa"] = {"dias_con_camara": m.get("dias_con_camara"),
                       "muestras": {h: H.get("muestras") for h, H in m.get("horizontes", {}).items()},
                       "objetivos": {f"{h}h_{n}": o for h, H in m.get("horizontes", {}).items()
                                     for n, o in H.get("objetivos", {}).items()}}
    return json.loads(json.dumps(lin).replace("NaN", "null"))


def guardar(dir_datos, fecha):
    d = os.path.join(dir_datos, "historial", fecha)
    os.makedirs(d, exist_ok=True)
    copiados = [f for f in ARCHIVOS if os.path.exists(os.path.join(dir_datos, f))]
    for f in copiados:
        shutil.copy2(os.path.join(dir_datos, f), os.path.join(d, f))
    ruta = os.path.join(dir_datos, "historial", "resumen.jsonl")
    lineas = []
    if os.path.exists(ruta):
        lineas = [json.loads(l) for l in open(ruta, encoding="utf-8") if l.strip()]
    lineas = [l for l in lineas if l.get("fecha") != fecha] + [resumen(dir_datos, fecha)]
    lineas.sort(key=lambda l: l["fecha"])
    with open(ruta, "w", encoding="utf-8") as fh:
        for l in lineas:
            fh.write(json.dumps(l, ensure_ascii=False, separators=(",", ":")) + "\n")
    borrados = rotar(os.path.join(dir_datos, "historial"))
    return {"fecha": fecha, "copiados": copiados, "dias_en_resumen": len(lineas), "borrados": borrados}


def rotar(dir_h, max_bytes=MAX_BYTES):
    dias = sorted(x for x in os.listdir(dir_h) if os.path.isdir(os.path.join(dir_h, x)))
    tam = lambda: sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(dir_h) for f in fs)
    borrados = []
    while len(dias) > 1 and tam() > max_bytes:
        shutil.rmtree(os.path.join(dir_h, dias[0])); borrados.append(dias.pop(0))
    return borrados


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--fecha", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    a = ap.parse_args(argv)
    print(json.dumps(guardar(a.datos, a.fecha), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
