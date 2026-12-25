"""Ruta principal y ruta alternativa real de cada parque a cada centro (OSRM + OpenStreetMap). Lo ejecuta GitHub Actions."""
import json, math, os, re, sys, time, unicodedata
UA = {"User-Agent": "centros-ceis-rioja/1.0 (github.com/rauladper-oss)"}
OSRM = "https://router.project-osrm.org/route/v1/driving/"
CERCA, MAXCOMUN = 40, 0.6      # m para considerar "misma calle"; parte del camino que pueden compartir

def m(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)
def largo(l): return sum(m(a, b) for a, b in zip(l, l[1:]))
def trocea(l, paso=25):
    out = [l[0]]
    for a, b in zip(l, l[1:]):
        n = max(1, int(m(a, b) // paso))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)]
    return out
def rejilla(ps):
    g = {}
    for p in ps: g.setdefault((int(p[0] * 2000), int(p[1] * 1500)), []).append(p)
    return g
def cerca(p, g):
    i, j = int(p[0] * 2000), int(p[1] * 1500)
    return min((m(p, q) for x in (-1, 0, 1) for y in (-1, 0, 1) for q in g.get((i + x, j + y), [])), default=999)
def comun(alt, main):
    g = rejilla(trocea(main)); t = trocea(alt)
    return sum(cerca(p, g) < CERCA for p in t) / len(t)
def vuelve(l):
    """parte del camino que se recorre dos veces (ir a un punto y volver)"""
    t = trocea(l); g, n = {}, 0
    for i, p in enumerate(t):
        k = (int(p[0] * 8000), int(p[1] * 6000))
        if any(i - j > 6 for j in g.get(k, [])): n += 1
        g.setdefault(k, []).append(i)
    return n / len(t)
def paso(alt, main):
    """punto de la alternativa más separado de la principal"""
    s = trocea(main, 60)
    return max(trocea(alt, 60), key=lambda p: min(m(p, q) for q in s))
def candidatos(main):
    """listas de puntos de paso a un lado y otro del camino principal: uno en medio, o dos para ir en paralelo"""
    L = largo(main); t = trocea(main); out = []
    def lado(f, d):
        i = int(len(t) * f); a, b = t[max(0, i - 4)], t[min(len(t) - 1, i + 4)]; k = 111320 * math.cos(math.radians(a[0]))
        dy, dx = (b[0] - a[0]) * 111320, (b[1] - a[1]) * k; h = math.hypot(dx, dy) or 1
        return (t[i][0] + d * dx / h / 111320, t[i][1] - d * dy / h / k)
    for d in (max(150, L * .1), max(300, L * .25)):
        for s in (1, -1):
            out += [[lado(.5, s * d)], [lado(.2, s * d), lado(.8, s * d)]]
    return out
def elige(o, d, ruta):
    """ruta(puntos, alternativas) -> [(segundos, metros, [(lat, lon)...])]"""
    r = ruta([o, d], True)
    if not r: return None
    pr = r[0]; ops = list(r[1:])
    tope = pr[0] * 1.8 + 180
    def vale(x): return x[0] <= tope and x[1] > 0 and vuelve(x[2]) < .06 and comun(x[2], pr[2]) <= MAXCOMUN
    ops = [x for x in ops if vale(x)]
    if not ops:
        for c in candidatos(pr[2]):
            for x in ruta([o, *c, d], False):
                if vale(x): ops.append(x + (c,))
            if len(ops) > 1: break
    res = {"min": round(pr[0] / 60, 1), "km": round(pr[1] / 1000, 1)}
    for x in sorted(ops, key=lambda x: x[0]):
        t = trocea(x[2], 60); en = lambda q: min(t, key=lambda p: m(p, q))
        for v in [[paso(x[2], pr[2])], [t[int(len(t) * .3)], t[int(len(t) * .7)]]] + ([[en(q) for q in x[3]]] if len(x) > 3 else []):
            y = ruta([o, *v, d], False)      # con esos puntos de paso tiene que salir de verdad otro camino
            if y and vale(y[0]):
                res["alt"] = {"min": round(y[0][0] / 60, 1), "km": round(y[0][1] / 1000, 1), "via": [[round(q[0], 6), round(q[1], 6)] for q in v], "comun": round(comun(y[0][2], pr[2]), 2)}
                return res
    return res

def main():
    import requests
    S = requests.Session(); S.headers.update(UA)
    def get(u, **k):
        for i in range(4):
            try:
                r = S.get(u, timeout=60, **k)
                if r.status_code == 200: return r.json()
            except Exception: pass
            time.sleep(4 * (i + 1))
        return None
    def ruta(ps, alt):
        time.sleep(1.05)
        j = get(OSRM + ";".join(f"{p[1]:.6f},{p[0]:.6f}" for p in ps), params={"overview": "full", "geometries": "geojson", "alternatives": "3" if alt else "false", "continue_straight": "true"})
        return [(x["duration"], x["distance"], [(c[1], c[0]) for c in x["geometry"]["coordinates"]]) for x in (j or {}).get("routes", [])]
    def nomi(**q):
        time.sleep(1.1)
        r = get("https://nominatim.openstreetmap.org/search", params={**q, "format": "json", "limit": 3, "countrycodes": "es", "viewbox": "-3.2,42.7,-1.6,41.9", "bounded": 1})
        return [(float(x["lat"]), float(x["lon"]), x) for x in r or []]
    nz = lambda s: re.sub(r"[^a-z0-9 ]", " ", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower())
    VAC = set("de del la el los las y e i p c ceip ies cra seccion centro dia residencia municipal colegio escuela infantil privado san santa nuestra senora participacion activa hogar".split())
    inv = json.load(open("tools/centros.json")); geo = json.load(open("tools/coords.json")) if os.path.exists("tools/coords.json") else {}
    # edificios de OSM: centros docentes y residencias
    osm = []
    q = '[out:json][timeout:120];(nwr["amenity"~"^(school|kindergarten|college|nursing_home|social_facility|social_centre|community_centre)$"](41.9,-3.2,42.7,-1.6););out center tags;'
    try:
        r = S.post("https://overpass-api.de/api/interpreter", data={"data": q}, timeout=180); osm = [(e.get("lat") or e["center"]["lat"], e.get("lon") or e["center"]["lon"], e["tags"]) for e in r.json()["elements"] if "tags" in e]
    except Exception as e: print("overpass", e)
    print("edificios OSM", len(osm)); pueblos = {}
    for k, n in inv["parques"].items():
        if "parque_" + k in geo: continue
        fire = nomi(q="parque de bomberos " + {"najera": "Nájera", "haro": "Haro", "arnedo": "Arnedo", "calahorra": "Calahorra"}[k])
        sitio = {"najera": "Carretera de Huércanos, Nájera", "haro": "Travesía del Comercio, Haro"}.get(k)
        r = fire or (nomi(q=sitio) if sitio else [])
        if r: geo["parque_" + k] = [r[0][0], r[0][1], "OSM " + r[0][2]["display_name"][:60]]
    for c in inv["centros"]:
        if c["id"] in geo: continue
        if c["loc"] not in pueblos: pueblos[c["loc"]] = (nomi(q=c["loc"] + ", La Rioja") or [None])[0]
        p = pueblos[c["loc"]]
        if not p: continue
        near = lambda l: [x for x in l if m(x, p) < 3500]
        w = set(nz(c["name"].split(" · ")[0]).split()) - VAC - set(nz(c["loc"]).split()); best = None
        am = {"I": ("kindergarten",), "P": ("school",), "M": ("school",), "S": ("school", "college"), "R": ("nursing_home", "social_facility"), "D": ("social_facility", "social_centre"), "H": ("social_centre", "community_centre", "social_facility")}[c["t"]]
        cand = [x for x in near(osm) if x[2]["amenity"] in am]
        hit = [x for x in cand if w and w <= set(nz(x[2].get("name", "")).split())]
        if hit: best = [*hit[0][:2], "edificio"]
        elif c["name"].startswith("CRA") and len(cand) == 1: best = [*cand[0][:2], "edificio"]
        if not best and c["dir"]:
            calle = re.sub(r"\b(C/|s/n|bis)|,?\s*\d+ª planta", "", c["dir"]).strip(" ,").replace("Avda.", "Avenida").replace("Ctra.", "Carretera")
            r = near(nomi(q=f"{calle}, {c['loc']}")) or near(nomi(q=f"{re.sub(r',.*', '', calle)}, {c['loc']}"))
            if r: best = [r[0][0], r[0][1], "portal" if r[0][2].get("type") == "house" or r[0][2].get("addresstype") in ("building", "place", "amenity") else "calle"]
        geo[c["id"]] = best or [p[0], p[1], "pueblo"]
    json.dump(geo, open("tools/coords.json", "w"), ensure_ascii=False, indent=0)
    out = json.load(open("rutas.json")) if os.path.exists("rutas.json") else {}
    for c in inv["centros"]:
        g = geo.get(c["id"])
        for k in inv["parques"]:
            o = geo.get("parque_" + k); key = c["id"] + "|" + k
            if key in out or not g or not o: continue
            r = elige(tuple(o[:2]), tuple(g[:2]), ruta)
            if r: out[key] = {**r, "pos": g[2]}
        json.dump(out, open("rutas.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print("rutas", len(out), "con alternativa", sum("alt" in v for v in out.values()))
if __name__ == "__main__": main()
