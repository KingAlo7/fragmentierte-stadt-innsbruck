"""Betriebe aus OSM: jeder Laden, jedes Lokal, Büro, jede Werkstatt, Praxis, Schule … als Punkt mit Art und Branche.

Aufruf: python -m stadtsim.schritte.osm_betriebe <stadt>   ->  daten/osm_betriebe.json

Die Zuordnung von Tags zu Branche und typischer Größe steht in stadtsim/vorgaben/betriebe.toml ([arten]).
Flächen (Gebäude oder Grundstücke mit Betriebs-Tag) werden durch ihren Mittelpunkt vertreten.
"""
import json, tomllib
import osmium, shapely
from pathlib import Path
from stadtsim.profil import aus_argv

P = aus_argv()
S, W, N, E = P.bbox
_V = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'betriebe.toml', 'rb'))
ARTEN = _V['arten']
import re
SCHULEN = [(re.compile(m, re.I), name, groesse) for m, name, groesse in _V['schulen']['muster']]
SCHLUESSEL = sorted({k.split('=')[0] for k in ARTEN})


def art(t):
    """Erster passender Eintrag (genauer Wert vor 'schlüssel=*'), in der Reihenfolge der Schlüssel in betriebe.toml."""
    for k in SCHLUESSEL:
        v = t.get(k)
        if not v or v == 'no': continue
        if f'{k}={v}' in ARTEN: return f'{k}={v}'
        if f'{k}=*' in ARTEN and k not in ('amenity', 'tourism', 'leisure', 'landuse', 'man_made'): return f'{k}=*'
    return None


def eintrag(t, lat, lon, typ, osm_id, flaeche=None):
    a = art(t)
    if not a or not (S <= lat <= N and W <= lon <= E): return None
    br, name, groesse, je_m2 = ARTEN[a]
    if a == 'amenity=school':   # Schulart aus school:AT bzw. Name
        text = ' '.join(t.get(k, '') for k in ('school:AT', 'name', 'official_name', 'school'))
        for rx, n_, g_ in SCHULEN:
            if rx.search(text): name, groesse = f'Schule: {n_}', g_; break
    if groesse <= 0 and je_m2 <= 0: return None
    return {'osm': f'{typ}/{osm_id}', 'lat': round(lat, 7), 'lon': round(lon, 7), 'art': a, 'branche': br, 'typ': name,
            'groesse': groesse, 'je_m2': je_m2, 'name': t.get('name', ''), 'oeffnungszeiten': t.get('opening_hours', ''),
            'beschaeftigte_osm': t.get('employees', ''), 'flaeche': flaeche, 'zimmer': zimmer(t)}


def zimmer(t):
    """Zimmer eines Beherbergungsbetriebs laut OSM (rooms, sonst beds / 2); 0 = unbekannt."""
    for k, f in (('rooms', 1), ('beds', 0.5)):
        try: return max(0, round(float(str(t.get(k, '')).split(';')[0]) * f))
        except ValueError: pass
    return 0


class H(osmium.SimpleHandler):
    def __init__(s):
        super().__init__(); s.out = []

    def node(s, n):
        if not n.tags or not n.location.valid(): return
        e = eintrag({k.k: k.v for k in n.tags}, n.location.lat, n.location.lon, 'node', n.id)
        if e: s.out.append(e)

    def area(s, a):
        t = {k.k: k.v for k in a.tags}
        if not art(t): return
        try:
            ringe = [[(nd.lon, nd.lat) for nd in r] for r in a.outer_rings()]
        except Exception:
            return
        ringe = [r for r in ringe if len(r) >= 4]
        if not ringe: return
        pts = ringe[0]
        # Fläche des Geländes (vereinfacht, ~1 m) für die Gebäude darauf; nur für flächenabhängige Arten
        poly = None
        a_ = art(t)
        if a_ and ARTEN[a_][3] > 0:
            g = shapely.MultiPolygon([shapely.Polygon(r) for r in ringe]).buffer(0).simplify(1e-5)
            if not g.is_empty: poly = shapely.to_wkt(g, rounding_precision=6)
        e = eintrag(t, sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts), 'way' if a.from_way() else 'relation', a.orig_id(), poly)
        if e: s.out.append(e)


h = H(); h.apply_file(str(P.osm_pbf), locations=True)
json.dump(h.out, open(P.daten('osm_betriebe.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
from collections import Counter
c = Counter(e['branche'] for e in h.out)
print(len(h.out), 'Betriebe aus OSM |', ', '.join(f'{k} {v}' for k, v in sorted(c.items())))
