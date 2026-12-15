"""Ordnet die Verkehrszählstellen (Land Tirol / ASFINAG) Straßenabschnitten aus OpenStreetMap zu.

Aufruf: python -m stadtsim.schritte.zaehlstellen <stadt>   ->  daten/traffic.json
 - Zählstellen: zaehlstellen.toml im Stadtordner
 - quellen.strassen_overpass: Overpass-Export der Hauptstraßen (out geom)
 - daten/profiles.json: mittlere Stundenwerte je Zählstelle und Richtung (tagesgang.py)
Jede Straße (Filter nach ref/Name) wird auf die nächstgelegene Zählstelle derselben Straße aufgeteilt.
"""
import json, sys, math

from stadtsim.profil import aus_argv
P = aus_argv()
KX, KY = P.proj.kx, P.proj.ky
ZIELE = {k: tuple(v) for k, v in P.zaehl['ziele'].items()}
# id, Name, Straße, KFZ/24h (JDTV), LkwÄ/24h, Jahr, Filter(ref, Namen oder None), Anker (lat,lon), Radius m, Ziel Richtung 1
ST = [(z['id'], z['name'], z['strasse'], z['jdtv'], z['lkw'], z['jahr'],
       (z['filter_ref'], {n or None for n in z['filter_namen']} if 'filter_namen' in z else None),
       tuple(z['anker']), z['radius_m'], ZIELE[z['ziel']] if isinstance(z['ziel'], str) else tuple(z['ziel']))
      for z in P.zaehl['stelle']]

def dist(a, b):
    return math.hypot((a[0] - b[0]) * KY, (a[1] - b[1]) * KX)

def dp(pts, tol):
    if len(pts) < 3: return pts
    a, b = pts[0], pts[-1]
    ax, ay, bx, by = a[1] * KX, a[0] * KY, b[1] * KX, b[0] * KY
    L = math.hypot(bx - ax, by - ay) or 1e-9
    mi, md = 0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i][1] * KX, pts[i][0] * KY
        d = abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / L
        if d > md: mi, md = i, d
    if md <= tol: return [a, b]
    return dp(pts[:mi + 1], tol)[:-1] + dp(pts[mi:], tol)

roads = json.load(open(P.pfad(P['quellen']['strassen_overpass']), encoding='utf8'))['elements']
prof = P.json('daten', 'profiles.json')

def match(t, flt):
    ref, names = flt
    if t.get('ref', '').replace(' ', '').split(';')[0] != ref: return False
    if t.get('highway', '').endswith('_link'): return False
    return names is None or t.get('name') in names

# Mittlerer Tagesgang (normiert) für Autobahnen aus allen Landeszählstellen
def norm(v):
    s = sum(v) or 1; return [x / s for x in v]
avg = {'werktag': [0] * 24, 'wochenende': [0] * 24}
for p in prof.values():
    for d in p['dirs']:
        for k in avg:
            n = norm(d[k]); avg[k] = [a + b for a, b in zip(avg[k], n)]
for k in avg: avg[k] = norm(avg[k])

out = []
for s in ST:
    sid, name, road, jdtv, lkw, year, flt, anchor, R, target = s
    rivals = [r for r in ST if r[6][0] == flt[0] and r is not s]
    paths = []
    for el in roads:
        t = el['tags']
        if not match(t, flt): continue
        g = [(p['lat'], p['lon']) for p in el['geometry']]
        mid = g[len(g) // 2]
        dm = dist(mid, anchor)
        if dm > R: continue
        if any(dist(mid, r[7]) < dm and match(t, r[6]) for r in rivals): continue
        # Richtung 1 = vorwärts entlang der Geometrie
        fwd = dist(g[-1], target) < dist(g[0], target)
        if not fwd: g = g[::-1]
        ow = t.get('oneway') in ('yes', '1', 'true') or t.get('highway') == 'motorway'
        dirs = [0, 1]
        if ow:
            dirs = [0] if fwd else [1]
        g = dp(g, 4)
        paths.append({'c': [[round(a, 5), round(b, 5)] for a, b in g], 'd': dirs})
    if not paths:
        print('KEIN ABSCHNITT', sid, name); continue
    # Stationsposition: nächster Punkt auf dem Korridor zum Anker
    best = min((pt for p in paths for pt in p['c']), key=lambda pt: dist(pt, anchor))
    if sid in prof:
        dirs = [{'label': d['dir'], 'werktag': d['werktag'], 'wochenende': d['wochenende']} for d in prof[sid]['dirs']]
        est = False
    else:
        half = jdtv / 2
        dirs = [{'label': lbl, 'werktag': [round(x * half * 1.04, 1) for x in avg['werktag']],
                 'wochenende': [round(x * half * 0.9, 1) for x in avg['wochenende']]} for lbl in ('Richtung 1', 'Richtung 2')]
        est = True
    out.append({'id': sid, 'name': name, 'road': road, 'jdtv': jdtv, 'lkw': lkw, 'year': year,
                'pos': best, 'paths': paths, 'dirs': dirs, 'est': est, 'asfinag': sid.startswith('A')})
    print(sid, name, len(paths), 'Abschnitte', 'geschätzt' if est else 'gemessen')
json.dump(out, open(P.daten('traffic.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
