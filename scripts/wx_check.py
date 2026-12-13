"""¿Hay pasada nueva de algún modelo en Open-Meteo? (Jorge 2026-12-13: «pintar cada vez que hay datos nuevos»)
Lee la hora en que Open-Meteo dejó lista la última pasada de cada modelo (meta.json) y la compara con la que se usó
en las mallas (data/wx/runs.json). Escribe en GITHUB_OUTPUT: run=1 si toca regenerar, region=1 si también la regional.
Uso: python3 wx_check.py data/wx"""
import json, os, sys, time, calendar, urllib.request

d = sys.argv[1]
MODELS = ["ecmwf_ifs", "ncep_gfs013", "ukmo_global_deterministic_10km", "meteofrance_arome_france_hd", "meteofrance_arpege_europe"]

def age(f):   # minutos desde que se generó la malla
    try:
        at = json.load(open(os.path.join(d, f)))["at"]
        return int((time.time() - calendar.timegm(time.strptime(at, "%Y-%m-%dT%H:%M:%SZ"))) / 60)
    except Exception:
        return 99999

cur = {}
for m in MODELS:
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.open-meteo.com/data/{m}/static/meta.json",
                                    headers={"User-Agent": "skimo-pirineo/0.1"}), timeout=20) as r:
            cur[m] = json.load(r)["last_run_availability_time"]
    except Exception as e:
        print("Aviso meta", m, e)
try:
    prev = json.load(open(os.path.join(d, "runs.json")))
except Exception:
    prev = {}
new = [m for m, t in cur.items() if t > prev.get(m, 0)]
A, R = age("grid.json"), age("grid-region.json")
# pasada nueva (y la malla tiene al menos 20 min, para no encadenar) o, por si acaso, cada 3 h
run = (bool(new) and A >= 20) or A >= 180
region = run and R >= 330   # la regional (Pirineos, Alpes, Europa) como mucho cada ~6 h: límite gratuito de Open-Meteo
print(f"Pasadas nuevas: {new or 'ninguna'} · malla Aran {A} min, regional {R} min → run={run} region={region}")
json.dump(cur, open("runs-new.json", "w"))
with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as o:
    o.write(f"run={int(run)}\nregion={int(region)}\n")
