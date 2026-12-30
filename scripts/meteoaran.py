"""Previsión de texto de Meteoaran (meteorólogos de Aran) -> JSON para el «Parte del día» del visor.
Uso: python3 meteoaran.py salida.json
Meteoaran no tiene API: se lee la página pública de predicción. Si cambia el formato, falla con un aviso y no
se sobrescribe el último fichero bueno. Uso personal (Jorge); citar siempre la fuente con enlace."""
import html, json, os, re, sys, time, urllib.parse, urllib.request

URL = "https://meteoaran.com/es/forecast"
DAYS = r"(Lunes|Martes|Miércoles|Jueves|Viernes|Sábado|Domingo)\s+\d{1,2}\s+(?:de\s+)?\w+\s*:?"   # «Lunes 7 de diciembre», «Lunes 7 diciembre» o «Sábado 12 de diciembre:» (cambian el formato)

raw = urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "skimo-pirineo/0.1 (uso personal)"}), timeout=60).read().decode("utf-8", "replace")
# Imagen de la previsión (mapa de Aran con sus símbolos): va firmada y caduca en 15 min, así que se descarga ya
img = None
published = None   # hora en que Meteoaran subió la imagen del parte (cabecera Last-Modified de S3), en UTC
m = re.search(r'src="/_next/image\?url=(https%3A%2F%2Fmeteoaran\.s3[^&"]*?Prevision[^&"]+)', raw)
if m:
    try:
        src = urllib.parse.unquote(m.group(1))
        resp = urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": "skimo-pirineo/0.1 (uso personal)"}), timeout=60)
        data = resp.read()
        lm = resp.headers.get("Last-Modified")
        if lm:
            import email.utils
            published = email.utils.parsedate_to_datetime(lm).strftime("%Y-%m-%dT%H:%M:%SZ")
        if data[:4] == b"\x89PNG" or data[:3] == b"\xff\xd8\xff":
            img = "meteoaran.png" if data[:4] == b"\x89PNG" else "meteoaran.jpg"
            open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), img), "wb").write(data)
    except Exception as e:
        print("Aviso: no pude bajar la imagen de Meteoaran:", e)
raw = re.sub(r"<(script|style)[\s\S]*?</\1>", "", raw)
lines = [html.unescape(re.sub(r"\s+", " ", x)).replace("﻿", "").strip() for x in re.sub(r"<[^>]+>", "\n", raw).split("\n")]
lines = [x for x in lines if x]
try:
    i0 = lines.index("Más reciente")
    i1 = lines.index("Histórico", i0)
except ValueError:
    # De madrugada (antes de publicar la previsión del día) Meteoaran deja la página sin
    # «Más reciente»: no es un fallo, se conserva la previsión anterior y no se avisa.
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if datetime.now(ZoneInfo("Europe/Madrid")).hour < 11:
        print("Meteoaran aún no ha publicado la previsión de hoy: se conserva la anterior.")
        sys.exit(0)
    raise SystemExit("Aviso: Meteoaran ha cambiado el formato de la página (no encuentro «Más reciente» / «Histórico»)")
date = next((x for x in lines[max(0, i0 - 3):i0] if re.fullmatch(r"\d{2}/\d{2}/\d{4}", x)), None)
body = lines[i0 + 1:i1]
out = {"img": img, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "published": published, "date": date, "url": URL, "headline": "", "days": []}
cur = None
k = 0
while k < len(body):
    x = body[k]
    if re.fullmatch(DAYS, x):
        cur = {"title": x.rstrip(" :"), "text": [], "temps": {}}; out["days"].append(cur)
    elif cur is None:
        out["headline"] = (out["headline"] + " " + x).strip()
    elif x.startswith("🌡"):
        # formato de nov. 2026: «🌡️ Arties: 4° / 8°» en una sola línea (antes, nombre y «: 2 °C / 10 °C» en dos)
        m = re.match(r"^🌡\W*\s*([^:]+?)\s*:\s*(-?\d+)\s*°\s*C?\s*/\s*(-?\d+)\s*°", x)
        if m:
            cur["temps"][m.group(1).strip()] = f"{m.group(2)} °C / {m.group(3)} °C"
    elif k + 1 < len(body) and re.match(r"^:\s*-?\d+\s*°C\s*/\s*-?\d+\s*°C", body[k + 1]):   # «Betren» + «: 2 °C / 10 °C»
        cur["temps"][x] = body[k + 1].lstrip(": ").strip(); k += 1
    else:
        cur["text"].append(x)
    k += 1
for d in out["days"]: d["text"] = " ".join(d["text"])
if not out["days"]:
    # 25 y 29-dic-2026: a ratos la página sale sin los días (solo titular). Si la previsión guardada
    # tiene menos de 36 h se conserva sin avisar; si es más vieja, sí es un fallo (¿formato nuevo?).
    try:
        prev = json.load(urllib.request.urlopen("https://raw.githubusercontent.com/Awasmil/skimo-tiles/main/data/meteoaran.json", timeout=30))
        age = time.time() - time.mktime(time.strptime(prev.get("at", ""), "%Y-%m-%dT%H:%M:%SZ")) + time.timezone
    except Exception:
        age = 1e9
    if age < 36 * 3600:
        print(f"Meteoaran sin días ahora mismo; se conserva la previsión guardada (de hace {age / 3600:.0f} h).")
        sys.exit(0)
    raise SystemExit("Aviso: Meteoaran sin días de previsión desde hace más de 36 h (¿formato nuevo?)")
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("Meteoaran", date, "·", len(out["days"]), "días ·", out["headline"][:80])
