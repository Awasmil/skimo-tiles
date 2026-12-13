"""Mallas de prevision para el visor (Open-Meteo), respetando su limite de ~600 puntos por minuto.
Uso: python3 wx_grids.py CARPETA
Escribe CARPETA/grid.json (malla ~4 km: temperatura, viento, rachas, nieve, precipitacion, nubes, isoterma 0)
y CARPETA/wind.json (malla ~1,6 km de AROME 1,3 km: componentes u, v del viento en m/s)."""
import json, os, sys, time, urllib.request

out = sys.argv[1]
OM = "https://api.open-meteo.com/v1/forecast"
CHUNK, PAUSE = 300, 40   # puntos por peticion y segundos de espera entre peticiones

def lattice(lo0, lo1, dlo, la0, la1, dla):
    lons, lats = [], []
    x = lo0
    while x <= lo1 + 1e-9: lons.append(round(x, 4)); x += dlo
    y = la0
    while y <= la1 + 1e-9: lats.append(round(y, 4)); y += dla
    return {"lo0": lo0, "dlo": dlo, "la0": la0, "dla": dla, "nc": len(lons), "nr": len(lats)}, [(lo, la) for la in lats for lo in lons]

def fetch(points, params):
    res = []
    for i in range(0, len(points), CHUNK):
        part = points[i:i + CHUNK]
        url = (f"{OM}?latitude={','.join(str(p[1]) for p in part)}&longitude={','.join(str(p[0]) for p in part)}&{params}")
        for k in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "skimo-pirineo/0.1"}), timeout=90) as r:
                    j = json.load(r); break
            except Exception as e:
                print("Open-Meteo reintento", k + 1, e); time.sleep(PAUSE * (k + 1))
        else:
            raise SystemExit("Open-Meteo no responde")
        res += j if isinstance(j, list) else [j]
        print(f"  {len(res)}/{len(points)} puntos"); time.sleep(PAUSE)
    return res

r1 = lambda v: None if v is None else round(v, 1)
os.makedirs(out, exist_ok=True)
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

# Malla general (~4 km), mejor combinacion de modelos
VARS = ["temperature_2m", "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m", "snowfall", "precipitation", "cloud_cover", "freezing_level_height",
        "wind_speed_850hPa", "wind_speed_700hPa"]   # viento en altura (~1500 y ~3000 m): rachas en cumbres (Jorge 2026-12-13)
L, pts = lattice(0.40, 1.40, 0.05, 42.50, 42.92, 0.035)
print("Malla general:", len(pts), "puntos")
# Máximo alcance de Open-Meteo (16 días). Desde la hora actual: cada hora los 3 primeros días y cada 3 h después
# (en esos pasos de 3 h, lluvia y nieve son la media horaria de las 3 h). "snow_acc" = nieve acumulada desde ahora.
def build(model, days, fname):
    global idx, h0
    r = fetch(pts, f"hourly={','.join(VARS)}&forecast_days={days}&timezone=Europe%2FMadrid" + (f"&models={model}" if model else ""))
    for x in r: conv(x)
    T = r[0]["hourly"]["time"]
    off = r[0].get("utc_offset_seconds", 3600)
    now_local = time.strftime("%Y-%m-%dT%H:00", time.gmtime(time.time() + off))
    h0 = max(0, next((i for i, t in enumerate(T) if t >= now_local), 0))
    # Los modelos de corto alcance devuelven vacio mas alla de su horizonte: se corta en la ultima hora con datos
    last = max((i for i, t in enumerate(T) if any(x["hourly"]["temperature_2m"][i] is not None for x in r)), default=len(T) - 1)
    idx = [i for i in range(h0, last + 1) if i - h0 < 72 or (i - h0) % 3 == 0]
    grid = {"at": now, "model": model or "best_match", "lattice": L, "time": [T[i] for i in idx], "elev": [x["elevation"] for x in r],
            "v": {v: [series(x, v) for x in r] for v in VARS}}
    grid["v"]["snow_acc"] = [acc(x) for x in r]
    grid["v"]["snowfall_t"] = [series(x, "snowfall_t") for x in r]
    grid["v"]["snow_acc_t"] = [acc(x, "snowfall_t") for x in r]
    # Variables que este modelo no da (todo vacio): fuera, para que el visor avise en vez de pintar ceros
    empty = {v for v in VARS if all(val is None for row in grid["v"][v] for val in row)}
    if "snowfall" in empty: empty |= {"snow_acc", "snowfall_t", "snow_acc_t"}
    for v in empty: del grid["v"][v]
    json.dump(grid, open(os.path.join(out, fname), "w"), separators=(",", ":"))
    print(fname, len(idx), "pasos")
    return grid

# Nieve (Jorge 2026-12-13): Open-Meteo convierte 1 mm de agua = 0,7 cm de nieve; Windy usa 1 mm = 1 cm.
# Se guardan dos versiones: "snowfall"/"snow_acc" = 1:10 (como Windy) y "snowfall_t"/"snow_acc_t" = según la temperatura
# (nieve húmeda cerca de 0 °C abulta menos, la fría y seca más). El visor deja elegir. Siempre es una estimación.
def ratio_t(T):
    if T is None: return 1.0
    pts_ = [(0, 0.8), (-5, 1.0), (-10, 1.3), (-15, 1.5)]
    if T >= 0: return 0.8
    for (t1, r1_), (t2, r2_) in zip(pts_, pts_[1:]):
        if T >= t2: return r1_ + (r2_ - r1_) * (t1 - T) / (t1 - t2)
    return 1.5
def conv(x):
    h = x["hourly"]; s0 = h.get("snowfall")
    if s0 is None: return x
    T = h.get("temperature_2m") or [None] * len(s0)
    h["snowfall"] = [None if v is None else v / 0.7 for v in s0]
    h["snowfall_t"] = [None if v is None else v / 0.7 * ratio_t(t) for v, t in zip(s0, T)]
    return x

def series(x, v):
    a = x["hourly"][v]
    if v in ("snowfall", "snowfall_t", "precipitation"):   # media de las horas que representa cada paso
        out_ = []
        for k, i in enumerate(idx):
            j = idx[k + 1] if k + 1 < len(idx) else min(i + 3, len(a))
            vals = [a[q] for q in range(i, max(j, i + 1)) if a[q] is not None]
            out_.append(r1(sum(vals) / len(vals)) if vals else None)
        return out_
    return [r1(a[i]) for i in idx]
def acc(x, key="snowfall"):
    a, s, res, last = x["hourly"][key], 0.0, [], h0
    for i in idx:
        s += sum(v for v in a[last:i + 1] if v is not None) if i >= last else 0
        last = i + 1
        res.append(round(s, 1))
    return res

# Mejor combinacion (por defecto) y dos modelos concretos para el selector del visor
best = build(None, 16, "grid.json")
idx_best, h0_best = idx, h0   # para alinear la malla regional con la de Aran
# Modelos concretos para el selector del visor (Jorge 2026-12-13: los mismos que la tabla de previsión)
grids = {"best_match": best}
for model, days, fname in [("meteofrance_arome_france_hd", 3, "grid-arome.json"), ("ecmwf_ifs", 15, "grid-ecmwf.json"),
                           ("gfs_seamless", 16, "grid-gfs.json"), ("icon_eu", 5, "grid-icon.json"),
                           ("ukmo_global_deterministic_10km", 7, "grid-ukmo.json")]:
    try:
        grids[model] = build(model, days, fname)
    except SystemExit as e:   # si un modelo falla, no se pierde el resto
        print("Aviso:", model, e)
idx, h0 = idx_best, h0_best

# «Máx.» (Jorge 2026-12-13): en cada punto y hora, la nieve del modelo que más da. El resto de variables, las de la mejor combinación.
# "maxsrc": qué modelo da el máximo de nieve acumulada en cada paso, en el punto más cercano a Baqueira (para enseñarlo en el visor).
try:
    mx = json.loads(json.dumps(best)); mx["model"] = "max"
    T = best["time"]; mods = [(m, g) for m, g in grids.items() if "snow_acc" in g["v"]]
    pos = {m: {t: k for k, t in enumerate(g["time"])} for m, g in mods}
    def at(m, g, var, p, t, frozen):
        k = pos[m].get(t)
        if k is None:   # fuera del alcance del modelo: la acumulada se queda en su último valor, la horaria no cuenta
            if not frozen or t < g["time"][0]: return None
            k = len(g["time"]) - 1
        return g["v"][var][p][k]
    npt = len(best["elev"]); bq = min(range(npt), key=lambda q: (L["lo0"] + (q % L["nc"]) * L["dlo"] - 0.93) ** 2 + (L["la0"] + (q // L["nc"]) * L["dla"] - 42.70) ** 2)
    for sfx in ("", "_t"):
        mx["v"]["snow_acc" + sfx] = [[max((v for v in (at(m, g, "snow_acc" + sfx, p, t, True) for m, g in mods) if v is not None), default=None) for t in T] for p in range(npt)]
        mx["v"]["snowfall" + sfx] = [[max((v for v in (at(m, g, "snowfall" + sfx, p, t, False) for m, g in mods if "snowfall" + sfx in g["v"]) if v is not None), default=None) for t in T] for p in range(npt)]
    mx["maxsrc"] = [max(mods, key=lambda mg: at(mg[0], mg[1], "snow_acc", bq, t, True) or -1)[0] for t in T]
    mx["maxsrc_t"] = [max(mods, key=lambda mg: at(mg[0], mg[1], "snow_acc_t", bq, t, True) or -1)[0] for t in T]
    json.dump(mx, open(os.path.join(out, "grid-max.json"), "w"), separators=(",", ":"))
    print("grid-max.json con", [m for m, _ in mods])
except Exception as e:
    print("Aviso: grid-max", e)

# Malla regional gruesa (~25 km): Pirineos y Alpes, mejor combinacion, cada 3 h (pedido por Jorge 2026-11-28).
# Solo cada 6 horas (WX_REGION=1) para no pasar del limite gratuito de Open-Meteo. Se pinta fuera de Aran.
if os.environ.get("WX_REGION") == "1":
    REG = [("Pirineos", lattice(-2.4, 3.6, 0.30, 41.8, 43.6, 0.22)), ("Alpes", lattice(5.0, 16.0, 0.30, 43.7, 48.0, 0.22))]
    rvars = [v for v in VARS if "hPa" not in v]   # la regional, sin niveles de presión (fichero más ligero)
    boxes = []
    try:
        idx = [i for i in idx_best if (i - h0_best) % 3 == 0]; h0 = h0_best
        for name, (Lr, pr) in REG:
            print("Malla regional", name, len(pr), "puntos")
            rr = [conv(x) for x in fetch(pr, f"hourly={','.join(rvars)}&forecast_days=16&timezone=Europe%2FMadrid")]
            box = {"name": name, "lattice": Lr, "elev": [x["elevation"] for x in rr], "v": {v: [series(x, v) for x in rr] for v in rvars}}
            box["v"]["snow_acc"] = [acc(x) for x in rr]
            box["v"]["snow_acc_t"] = [acc(x, "snowfall_t") for x in rr]
            box["v"]["snowfall_t"] = [series(x, "snowfall_t") for x in rr]
            boxes.append(box)
        T = rr[0]["hourly"]["time"]
        # Viento general (Jorge 2026-12-09): malla amplia de ~1 grado, tierra y mar, solo viento y rachas.
        # Va la ultima: el visor usa Pirineos/Alpes donde las hay y esta alrededor.
        try:
            Le, pe = lattice(-15.0, 20.0, 1.0, 34.0, 55.0, 1.0)
            print("Malla de viento general", len(pe), "puntos")
            wv = ["wind_speed_10m", "wind_gusts_10m", "wind_direction_10m"]   # dirección: partículas del visor (Jorge 2026-12-13)
            re_ = fetch(pe, f"hourly={','.join(wv)}&forecast_days=16&timezone=Europe%2FMadrid")
            boxes.append({"name": "Europa", "lattice": Le, "elev": [x.get("elevation", 0) for x in re_], "v": {v: [series(x, v) for x in re_] for v in wv}})
        except SystemExit as e:
            print("Aviso: malla de viento general", e)
        json.dump({"at": now, "model": "best_match", "time": [T[i] for i in idx], "boxes": boxes},
                  open(os.path.join(out, "grid-region.json"), "w"), separators=(",", ":"))
        print("grid-region.json", os.path.getsize(os.path.join(out, "grid-region.json")) // 1024, "kB")
    except SystemExit as e:
        print("Aviso: malla regional", e)

# Viento fino (~1,6 km) de AROME 1,3 km (~2 dias); u hacia el este y v hacia el norte, en m/s
import math
L2, pts2 = lattice(0.40, 1.40, 0.02, 42.50, 42.92, 0.015)
print("Viento AROME:", len(pts2), "puntos")
r = fetch(pts2, "hourly=wind_speed_10m,wind_direction_10m&models=meteofrance_arome_france_hd&forecast_days=2&timezone=Europe%2FMadrid&wind_speed_unit=ms")
time_ = r[0]["hourly"]["time"]
def comp(h, f):
    row = []
    for x in r:
        sp, d = x["hourly"]["wind_speed_10m"][h], x["hourly"]["wind_direction_10m"][h]
        row.append(None if sp is None or d is None else r1(f(sp, math.radians(d))))
    return row
wind = {"at": now, "lattice": L2, "time": time_,
        "u": [comp(h, lambda sp, d: -sp * math.sin(d)) for h in range(len(time_))],
        "v": [comp(h, lambda sp, d: -sp * math.cos(d)) for h in range(len(time_))]}
json.dump(wind, open(os.path.join(out, "wind.json"), "w"), separators=(",", ":"))
print("Listo:", {f: os.path.getsize(os.path.join(out, f)) // 1024 for f in ("grid.json", "wind.json")}, "kB")
