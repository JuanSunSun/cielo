# Cielo

¿Está despejado? Web app instalable (Chrome en Mac, iPhone) que muestra las nubes de
GOES-19 sobre Chile y la Patagonia **en su posición real** (corregidas de paralaje) y da
un veredicto para cualquier punto del mapa.

**App:** https://juansunsun.github.io/cielo/

## Cómo funciona

```
GitHub Actions (cada 15 min)                    App (navegador)
  procesar.py                                     index.html
  ├─ GOES-19 ABI-L2-ACMF  máscara de nubes        ├─ descarga data/latest.json + cuadros
  ├─ ABI-L2-CMIPF C14/C07 11.2 y 3.9 µm           ├─ pinta la capa de nubes (Leaflet)
  ├─ ABI-L2-ACHAF         altura del tope         ├─ clic → % de nubes en el radio,
  ├─ paralaje: nube → posición real               │   nube más cercana, velocidad y ETA
  ├─ niebla nocturna: BT11 − BT3.9 > 2.5 K        ├─ Open-Meteo: nubes por capas, rocío
  └─ rejilla 0.02° → data/f/*.bin.gz  ──Pages──▶  └─ modo rojo, sitios guardados, offline
```

Códigos de la rejilla: 0 sin dato · 1 despejado · 2 despejado dudoso (prob. de nube 0.35–0.5) · 3 nube baja
(<2.5 km) · 4 media · 5 alta (>6 km) · 6 niebla/estrato nocturno.

El histórico (~4 h) no se guarda en git: cada ejecución lo recupera del sitio publicado.

## Instalar la app

- **Mac (Chrome):** abre la URL → icono de instalar en la barra de direcciones (o menú ⋮ → *Transmitir, guardar y compartir* → *Instalar página como app*).
- **iPhone (Safari o Chrome):** abre la URL → Compartir → *Añadir a pantalla de inicio*.

## Límites

- Cobertura 17.5°S–56°S, 64°W–76°W. Euskadi no: GOES-19 la ve casi rasante; haría falta MTG/Meteosat (EUMETSAT, con claves).
- Latencia: imagen de ~10–20 min + hasta 15 min de la tarea programada (GitHub puede retrasarla).
- Resolución ~2 km. El test de niebla puede dar falsos positivos sobre desiertos (Atacama) por la emisividad de la arena a 3.9 µm.
- GitHub desactiva las tareas programadas tras 60 días sin commits: si pasa, *Actions → Mapa de nubes → Enable workflow*.

## Desarrollo local

```
pip install -r requirements.txt
python procesar.py --salida _site      # descarga GOES-19 real
cp -r app/. _site/ && python -m http.server -d _site 8000
```

## Movimiento de las nubes y pronóstico a corto plazo

`movimiento.py` mide hacia dónde se mueven las nubes comparando el cuadro más reciente con el de ~30 min antes
(correlación de fase por teselas de ~210 km; los bordes rectos, que solo fijan la componente perpendicular,
se resuelven con las teselas vecinas por mínimos cuadrados robustos). El resultado va en `data/latest.json`
(`movimiento.vectores`, en km/h este/norte).

La app, para el punto elegido, mira el área aguas arriba (`posición − vector·t`, con el radio ensanchado un 20 %
de la distancia recorrida) cada 15 min hasta 3,5 h y resume cuándo entran o se van las nubes. Es una extrapolación:
no prevé nubes que se formen o se disipen, ni las ligadas al relieve. Fiable hasta ~2 h.

Prueba del módulo: `python tests/test_movimiento.py`.

### Cuánto se puede fiar (pruebas retrospectivas con GOES-19 real)

`python tests/hindcast.py DIR` repite el pronóstico sobre cuadros ya publicados y lo compara con lo que ocurrió
(DIR = carpeta con `latest.json` y `f/`; el flujo «Diagnóstico» los copia a la rama `diag-out`).
Primera medición, 3 h de datos del 9-oct-2026 a mediodía, Chile completo, fracción de nube en ~20 km:

| Horizonte | Error de la fracción: «no cambia» → advección | Punto despejado que pasa a nublado: detectado / falsas alarmas |
|---|---|---|
| +30 min | 7,3 % → 6,7 % | 25 % / 67 % |
| +60 min | 11,2 % → 10,5 % | 27 % / 63 % |
| +90 min | 13,9 % → 13,2 % | 25 % / 66 % |

Con nubes que se mueven > 10 km/h y movimiento repetido entre parejas de imágenes sube a ~60 % detectado
(con ~65 % de falsas alarmas, porque el aviso salta a partir del 25 % previsto). La mayor parte de la región
(costa, cordillera) tiene nubes casi estacionarias o que cambian de forma, donde extrapolar apenas mejora.
La app marca «Orientativo» cuando no se da esa condición.

Pendiente para mejorar: seguir el movimiento con el infrarrojo (BT 11 µm) en vez de la máscara binaria,
acumular semanas de verificación para calibrar probabilidades y mezclar con modelos numéricos más allá de 2 h.

## Registro de datos y corrección estadística

- `registro.py` (lo lanza `.github/workflows/registro.yml` al terminar cada ejecución del mapa) guarda, como mucho una vez por hora
  y para 456 puntos fijos (malla de 1°), lo que sabía el pronóstico por advección y, pasadas 1, 2 y 3 h, lo que ocurrió.
  Va a la rama `datos` (un solo commit; unos 100 KB al día; **tope de 40 MB** con borrado de lo más antiguo).
- `entrenar.py` (una vez al día, ~09 UTC) ajusta una regresión logística por horizonte y la compara en días no vistos
  con climatología, persistencia y advección (estas dos recalibradas). Solo publica `modelo.json` si hay ≥ 5 días y ≥ 20 000
  muestras y mejora el Brier de la advección en un 3 % o más. El informe queda en `datos/informe.txt`.
- La app aún **no** usa `modelo.json`: cuando exista y se haya comprobado que mejora, se conectará.
- Histórico del mapa: tope duro de 8 MB; el navegador baja primero el último cuadro y el resto en segundo plano
  (solo 3 con «ahorro de datos»).
- Pruebas: `python tests/test_registro.py DIR`, `python tests/test_entrenar.py`.

## Verdad-terreno local: la all-sky de casa

La cámara all-sky de Puerto Varas da la nube real en un punto, para aprender dónde se equivoca Cielo allí.

- **Entrada:** el NAS sube a la rama `allsky` un CSV por día, `allsky/AAAA-MM-DD.csv`, con `ts_utc`, `nube_frac` (0–1),
  `valida` (1/0), `modo` (dia/noche/crepusculo) y, si los hay, `hum_pct`, `temp_c`, `rocio_c`, `viento_kmh` de la estación de la cabaña.
- **Registro:** `sitio.py` (lo llama `registro.py --allsky DIR`) guarda en cada pasada del mapa (~15 min), para el punto de la cámara, lo que sabía el
  pronóstico y, después, lo que vieron el satélite y la cámara (+0/+1/+2/+3 h). Va a `datos/sitio/registro.jsonl.gz` (tope 5 MB).
  Si falta la rama `allsky` o algo falla, el registro general sigue igual.
- **Entrenamiento:** `entrenar_sitio.py` (con el entrenamiento diario) escribe `informe_sitio.txt` con la coincidencia satélite/cámara
  de día y de noche, y solo publica `modelo_sitio.json` con ≥ 14 días y ≥ 300 muestras si mejora en un 5 % de Brier la mejor
  referencia (persistencia de la cámara o advección, recalibradas) en días no vistos.
- La app aún no usa `modelo_sitio.json`.
- Nube aguas arriba: `registro.py` guarda en cada pasada, para cada punto, la fracción de nube a 20–80 km al oeste-suroeste
  (`so`, rumbos 202,5–292,5°) y al este (`se`, 22,5–112,5°, de control). `entrenar.py` las usa como dos variables más
  (modelo versión 2; las pasadas anteriores se rellenan con `relleno/sectores_2026-10-21_2026-12-29.jsonl.gz`, calculado
  con el archivo GOES-19 de NOAA y el mismo código). La app las calcula igual en el navegador (`sectorFrac`); una app antigua
  en caché no usa un modelo versión 2. Prueba: `python tests/test_sectores.py`.
- Métricas: `entrenar.py` y `entrenar_sitio.py` escriben además `metricas.json` y `metricas_sitio.json` (Brier, aciertos
  sí/no con el umbral del 50 %, pesos y si se publicó cada parte).

## Historial del aprendizaje

La rama `datos` se reescribe en cada pasada, así que los modelos de días anteriores se perdían. `historial.py` (tras el
entrenamiento diario) copia el modelo, las métricas y los informes del día a `historial/AAAA-MM-DD/` y añade una línea por
día a `historial/resumen.jsonl` (tope 20 MB, se borra lo más antiguo; el resumen se conserva).

## METAR de aeropuertos cercanos

`metar.py` (lo llama `registro.py` en cada pasada) pide los METAR de las últimas 3 h a aviationweather.gov para El Tepual
(SCTE, ~16 km al SO), Osorno (SCJO, ~78 km al N), Castro Mocopulli (SCPQ, ~129 km al SSO; automática, de noche suele dar
NCD) y Bariloche (SAZS, ~154 km al E, tras los Andes), y guarda los nuevos en `metar/ICAO/AAAA-MM.csv` con lo que veía el
satélite sobre cada aeropuerto (10 y 25 km). Es una observación
independiente del satélite y de la cámara, también de noche. Las octas se estiman de la mayor capa; NCD («sin nubes
detectadas») cuenta como 0 octas; CAVOK y NSC se anulan como medida de nubes (`nubes_valida` = 0) porque no
excluyen nube media ni alta. Si la API falla, el registro sigue igual. Prueba: `python tests/test_metar.py`.
- Prueba sintética (sin red): `python tests/test_sitio.py`.

## Despliegue en el NAS (Ugreen DXP4800 Plus, UGOS Pro)

Alternativa a GitHub Pages: un solo contenedor (`nas/Dockerfile`) con un servidor Python
(`nas/servidor.py`) y un bucle que ejecuta `procesar.py` cada 15 min (`nas/entrypoint.sh`).

- Código en `/volume1/docker/cielo/src`, datos en `/volume1/docker/cielo/data`. Ejemplo de compose: `nas/docker-compose.example.yaml`.
- Proyecto Docker `cielo`, ruta `docker/cielo`; su `docker-compose.yaml` usa `context: ./src`
  e `image: cielo:v2` (cambiar la etiqueta fuerza a reconstruir la imagen).
- Dentro de casa: `http://192.168.0.64:8765`.
- Fuera de casa: Tailscale en Docker (`nas/tailscale/`), que publica el puerto 8765 con HTTPS
  (`tailscale serve`). Requiere MagicDNS y HTTPS Certificates activos en la cuenta de Tailscale,
  la app de Tailscale conectada en el iPhone y una auth key propia en `TS_AUTHKEY` (no se guarda en git).

Notas aprendidas:
- No usar nginx: el usuario del worker no puede leer `/data` (ACL de UGOS); el servidor Python
  corre con el mismo usuario que escribe los datos.
- `.dockerignore` no debe excluir `nas/`.
- Tras cambiar el código, copiar `src` al NAS y reconstruir con una etiqueta nueva de imagen.

## Alertas por Telegram

`alertas.py` corre tras cada ciclo (cada 15 min) para un solo sitio y avisa cuando: se va a despejar
(1–3 h), van a llegar nubes, hay niebla/estrato nocturno, riesgo de rocío o lluvia. Usa la misma advección con
el viento a 850/700/300 hPa que el panel de la app. Cada tipo tiene enfriamiento (3–6 h) y por defecto
solo avisa de noche (`SOLO_NOCHE=1`): el aviso se abre 2 h antes del atardecer (`ANTES_ATARDECER_H`)
y mira hasta 6 h hacia delante, para organizar la tarde; el evento debe ocurrir con el sol a menos de −6°.
La lluvia (☔, Open-Meteo: ≥0,3 mm/h con prob. ≥40 % o ≥0,2 mm/h con ≥70 %, hasta `LLUVIA_HORAS`=3 h) avisa a cualquier hora.

- Configuración en `/volume1/docker/cielo/alertas.env` (plantilla: `alertas.env.example`; no va a git).
- Sin esa configuración, las alertas quedan desactivadas y el resto funciona igual.
- Pruebas: `python alertas.py --salida DIR --prueba` (muestra sin enviar), `--chat-id`, `--enviar-prueba`.
- El sitio se cambia desde la app (tocar un punto > «Avisarme de este sitio»): `nas/servidor.py` expone
  `GET/POST /api/alerta` y guarda `/data/alertas.json`; el cambio se aplica al momento y se avisa por Telegram.
  En GitHub Pages ese botón no aparece (no hay API).
- `alertas.py`, `nas/servidor.py` y `nas/entrypoint.sh` se montan desde el NAS: se editan sin reconstruir la imagen.

### Estación meteorológica local (opcional)

Si `/estacion/latest.json` existe (el receptor Ecowitt de `estacion-meteo` lo escribe cada ~60 s; se monta en solo
lectura) y tiene menos de 10 min, `alertas.py` lo usa; si falta o es viejo, todo sigue igual con Open-Meteo.

- **Rocío:** usa la temperatura y el punto de rocío medidos en vez de los del modelo (mismo umbral de 2 °C).
- **Lluvia:** avisa de «está cayendo ahora» si la estación mide ≥ 0,1 mm/h.
- **Niebla:** el aviso del satélite añade la lectura de la estación; `niebla_local` avisa cuando la estación marca
  niebla y el satélite no la clasifica como tal (solo de noche, enfriamiento 6 h).
- **Registro de pares:** cada ciclo añade una fila a `/data/comparacion_estacion.csv` (satélite en el radio del sitio
  frente a lo medido), para recalibrar umbrales con datos propios.

Estación en tejado, no estándar: valores válidos para tendencias y umbrales locales, no homologables.
