"""Nachbargemeinden der Kernstadt: Grenzen + generalisierte Flächen aus der OSM-Landnutzung.

Aufruf: python -m stadtsim.schritte.doerfer <stadt>   ->  daten/doerfer.json
 - quellen.nachbarn_overpass: Overpass-Export der Nachbargemeinden (admin_level=8, out geom)
 - roh/osm/lu.json: Landnutzung aus osm.py
 - Texte je Gemeinde: [dorf.*] in texte.toml
Ergänzt daten/boundaries.geojson um fehlende Nachbargemeinden (nur wenn welche fehlen) und schreibt Flächen je Dorf.
"""
import json, sys, math
from shapely.geometry import Polygon, MultiPolygon, Point
from shapely.ops import unary_union
from stadtsim.profil import aus_argv
P = aus_argv()

P_ = lambda lat, lon: P.proj.xy(lon, lat)                       # -> Meter
U = lambda x, y: tuple(round(v, 5) for v in P.proj.ll(x, y)[::-1])  # -> (Breite, Länge)

# Kategorie der Wohnfläche + Texte (Lage, Beschreibung, Bezug zum Modell); None = keine eigenen Flächen
DORF = {k: None if v.get('flaechen') is False else (v['kategorie'], v['lage'], v['text'], v['modell'])
        for k, v in P.texte.get('dorf', {}).items()}
GEW = {k for k, v in P.texte.get('dorf', {}).items() if v.get('gewerbe')}

def rings(ways):
    ways = [[(round(p['lon'], 6), round(p['lat'], 6)) for p in w] for w in ways]
    res = []
    while ways:
        r = ways.pop(0); ch = True
        while r[0] != r[-1] and ch:
            ch = False
            for i, w in enumerate(ways):
                if w[0] == r[-1]: r += w[1:]
                elif w[-1] == r[-1]: r += w[::-1][1:]
                elif w[-1] == r[0]: r = w[:-1] + r
                elif w[0] == r[0]: r = w[::-1][:-1] + r
                else: continue
                ways.pop(i); ch = True; break
        if r[0] == r[-1] and len(r) > 3: res.append(r)
    return res

nb = json.load(open(P.pfad(P['quellen']['nachbarn_overpass']), encoding='utf8'))['elements']
lu = json.load(open(P.osm('lu'), encoding='utf8'))['elements']
bnd = P.json('daten', 'boundaries.geojson')
n_bnd = len(bnd['features'])
have = {f['properties']['osm_id'] for f in bnd['features']}

def lu_polys(pred):
    out = []
    for el in lu:
        t = el.get('tags', {})
        if not pred(t): continue
        g = el['geometry']
        if len(g) < 4: continue
        try:
            pg = Polygon([P_(p['lat'], p['lon']) for p in g]).buffer(0)
            if pg.area > 500: out.append(pg)
        except Exception: pass
    return out
RES = lu_polys(lambda t: t.get('landuse') == 'residential')
IND = lu_polys(lambda t: t.get('landuse') in ('industrial', 'commercial', 'retail'))

# bestehende (handgezeichnete) Flächen, wie im Browser geglättet -> neue Flächen dürfen sie nicht überlappen
def chaikin(r, it=4):
    for _ in range(it):
        o = []
        for k in range(len(r)):
            p, q = r[k], r[(k + 1) % len(r)]
            o += [(.75 * p[0] + .25 * q[0], .75 * p[1] + .25 * q[1]), (.25 * p[0] + .75 * q[0], .25 * p[1] + .75 * q[1])]
        r = o
    return r
OLD = unary_union([Polygon([P_(la, lo) for la, lo in chaikin(a['coords'])]).buffer(0)
                   for a in P.json('inhalte.json')['areas']]).buffer(60)
areas = []
for e in nb:
    name = e['tags']['name']
    rs = rings([m['geometry'] for m in e['members'] if m['type'] == 'way' and m.get('role', 'outer') in ('outer', '') and 'geometry' in m])
    if e['id'] not in have:
        bnd['features'].append({'type': 'Feature', 'properties': {'name': name, 'kind': 'gemeinde', 'osm_id': e['id']},
            'geometry': {'type': 'MultiPolygon', 'coordinates': [[[[round(x, 5), round(y, 5)] for x, y in Polygon(r).simplify(0.00012).exterior.coords]] for r in rs]}})
    d = DORF.get(name)
    if not d: continue
    muni = unary_union([Polygon([P_(la, lo) for lo, la in r]).buffer(0) for r in rs])
    def islands(polys, minA, keep):
        sel = [p for p in polys if muni.contains(p.representative_point())]
        if not sel: return []
        u = unary_union(sel).buffer(70).buffer(-45).simplify(18).intersection(muni.buffer(-15)).difference(OLD)
        parts = list(u.geoms) if hasattr(u, 'geoms') else [u]
        parts = sorted([p for p in parts if p.geom_type == 'Polygon' and p.area >= minA], key=lambda p: -p.area)[:keep]
        return parts
    for i, pg in enumerate(islands(RES, 60000, 2)):
        areas.append({'id': 'dorf_' + str(e['id']) + '_' + str(i), 'cat': d[0], 'name': name + ('' if i == 0 else ' (Ortsteil)'),
                      'lage': d[1], 'text': d[2], 'modell': d[3],
                      'coords': [list(U(x, y)) for x, y in list(pg.exterior.coords)[:-1]]})
    if name in GEW:
        for pg in islands(IND, 50000, 1):
            areas.append({'id': 'gew_' + str(e['id']), 'cat': 'gewerbe', 'name': 'Gewerbegebiet ' + name,
                'lage': 'Talboden von ' + name + ', nahe der Autobahn',
                'text': 'Betriebs‑, Lager‑ und Handelsflächen außerhalb des Ortskerns, ausgewiesen als Industrie‑ bzw. Gewerbegebiet.',
                'modell': 'Gewerbeinsel an der Autobahn: Betriebe suchen billigen Boden und gute Erreichbarkeit – abseits der Wohngebiete.',
                'coords': [list(U(x, y)) for x, y in list(pg.exterior.coords)[:-1]]})
    print(name, [a['cat'] + ':' + str(len(a['coords'])) for a in areas if a['name'].startswith(name) or a['name'].endswith(name)])

if len(bnd['features']) > n_bnd:
    json.dump(bnd, open(P.daten('boundaries.geojson'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
json.dump(areas, open(P.daten('doerfer.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print(len(bnd['features']), 'Grenzen,', len(areas), 'neue Flächen')
