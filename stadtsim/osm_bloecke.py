"""Baublöcke mit Nutzung aus OpenStreetMap (globaler Rückfall, wenn keine amtliche Realnutzung vorliegt).

1. Das Untersuchungsgebiet wird entlang von Straßen, Bahnen und Flüssen in Flächen zerlegt (wie in einer
   Realnutzungskartierung, in der Verkehrsflächen eigene Flächen sind). Der Straßenraum (halbe Fahrbahnbreite
   je Klasse) wird abgezogen.
2. Jede Fläche wird an den OSM-Nutzungsflächen geteilt (landuse, leisure, amenity …); die Teile erhalten deren Kategorie.
3. Der Rest ohne Nutzungsangabe erhält die Kategorie der Gebäude darin (nach Grundfläche), sofern Gebäude mindestens
   osm_bloecke.min_bebauung der Fläche bedecken; sonst gilt er als offenes Land und entfällt.
Ausgabe im einheitlichen Format von normieren.py: kat, klasse (z. B. „OSM landuse=residential“), quelle.
"""
import json
from collections import Counter, defaultdict
import osmium
import shapely
from shapely import wkb
from shapely.geometry import shape, mapping, Polygon
from shapely.strtree import STRtree

# halbe Breite des Verkehrsraums in Metern
BREITE = {'motorway': 12, 'trunk': 10, 'primary': 8, 'secondary': 7, 'tertiary': 6, 'unclassified': 4, 'residential': 4,
          'living_street': 3, 'pedestrian': 3, 'motorway_link': 5, 'trunk_link': 5, 'primary_link': 5, 'secondary_link': 5,
          'tertiary_link': 4, 'rail': 5, 'river': 10, 'canal': 6}

# OSM-Nutzungsfläche -> (Kategorie, Bezeichnung)
def nutzung(t):
    lu, le, am, to = t.get('landuse'), t.get('leisure'), t.get('amenity'), t.get('tourism')
    if lu == 'residential': return 'wohnen'
    if lu == 'retail': return 'konsum'
    if lu in ('industrial', 'commercial'): return 'gewerbe'
    if lu == 'education' or am in ('school', 'university', 'college', 'hospital'): return 'sonst'   # Bildung: Regel in bloecke.py
    if lu in ('recreation_ground', 'allotments') or le in ('park', 'garden', 'pitch', 'sports_centre', 'stadium', 'golf_course',
            'playground', 'swimming_pool', 'water_park', 'ice_rink', 'track', 'miniature_golf', 'dog_park', 'horse_riding') \
            or to in ('zoo', 'theme_park', 'camp_site'):
        return 'erholung'
    return None


def schluessel(t):
    for k in ('landuse', 'leisure', 'amenity', 'tourism'):
        if t.get(k): return f'OSM {k}={t[k]}'
    return 'OSM'


GEB_KAT = {'house': 'wohnen', 'detached': 'wohnen', 'semidetached_house': 'wohnen', 'terrace': 'wohnen', 'apartments': 'wohnen',
           'residential': 'wohnen', 'bungalow': 'wohnen', 'villa': 'wohnen', 'farm': 'wohnen', 'dormitory': 'wohnen', 'yes': 'wohnen',
           'industrial': 'gewerbe', 'warehouse': 'gewerbe', 'manufacture': 'gewerbe', 'factory': 'gewerbe', 'commercial': 'gewerbe',
           'office': 'gewerbe', 'retail': 'konsum', 'supermarket': 'konsum', 'mall': 'konsum',
           'school': 'sonst', 'university': 'sonst', 'college': 'sonst', 'hospital': 'sonst', 'kindergarten': 'sonst'}


def bloecke_aus_osm(P):
    C = P.cfg.get('osm_bloecke', {})
    min_beb = C.get('min_bebauung', 0.05)
    M = P.proj.zu_m
    GEB = M(shapely.union_all([shape(f['geometry']).buffer(0) for f in P.json('daten', 'boundaries.geojson')['features']
                               if f['properties']['kind'] == 'gemeinde']))
    # --- Linien ---
    fab = osmium.geom.WKBFactory(); linien, puffer = [], []

    class H(osmium.SimpleHandler):
        def way(s, w):
            t = w.tags
            k = t.get('highway') if t.get('highway') in BREITE else 'rail' if t.get('railway') == 'rail' else \
                t.get('waterway') if t.get('waterway') in ('river', 'canal') else None
            if not k or t.get('tunnel', 'no') != 'no' or t.get('area') == 'yes': return
            try: g = M(wkb.loads(fab.create_linestring(w), hex=True))
            except Exception: return
            linien.append(g); puffer.append(g.buffer(BREITE[k], cap_style='flat'))
    H().apply_file(str(P.osm_pbf), locations=True)
    linien = [g for g in linien if g.intersects(GEB)]
    netz = shapely.union_all(linien + [GEB.boundary])
    flaechen = [f for f in shapely.get_parts(shapely.polygonize(shapely.get_parts(netz)))
                if GEB.contains(f.representative_point()) and f.area > 200]
    strasse = shapely.union_all([p for p in puffer if p.intersects(GEB)])
    # --- Nutzungsflächen und Gebäude ---
    nf = []   # (Geometrie, Kategorie, Bezeichnung)
    for el in P.json('roh', 'osm', 'lu.json')['elements']:
        k = nutzung(el.get('tags', {}))
        if not k: continue
        try: g = M(Polygon([(p['lon'], p['lat']) for p in el['geometry']])).buffer(0)
        except Exception: continue
        if not g.is_empty: nf.append((g, k, schluessel(el['tags'])))
    nf_tree = STRtree([g for g, _, _ in nf])
    gb = []
    for el in P.json('roh', 'osm', 'bld.json')['elements']:
        try: g = M(Polygon([(p['lon'], p['lat']) for p in el['geometry']])).buffer(0)
        except Exception: continue
        if not g.is_empty: gb.append((g, GEB_KAT.get(el.get('tags', {}).get('building', 'yes'), 'wohnen')))
    gb_tree = STRtree([g for g, _ in gb])
    # --- Flächen teilen und einordnen ---
    out, stat = [], Counter()
    for f in flaechen:
        f = f.difference(strasse)
        if f.is_empty or f.area < 200: continue
        teile = defaultdict(list)
        for i in nf_tree.query(f):
            g, k, bez = nf[i]
            if g.intersects(f): teile[(k, bez)].append(g.intersection(f))
        belegt = []
        # größere Nutzungen zuerst; kleinere, die in größeren liegen (Spielplatz im Park), überschreiben nicht doppelt
        for (k, bez), gs in sorted(teile.items(), key=lambda kv: -sum(x.area for x in kv[1])):
            u = shapely.union_all(gs)
            if belegt: u = u.difference(shapely.union_all(belegt))
            if u.area >= 200: out.append((u, k, bez)); belegt.append(u); stat['nutzung'] += 1
        rest = f.difference(shapely.union_all(belegt)) if belegt else f
        for r in shapely.get_parts(rest):
            if r.area < 200: continue
            flaeche = Counter()
            for i in gb_tree.query(r):
                g, k = gb[i]
                if g.intersects(r): flaeche[k] += g.intersection(r).area
            if sum(flaeche.values()) < min_beb * r.area: stat['offen'] += 1; continue
            k = flaeche.most_common(1)[0][0]
            out.append((r, k, f'OSM Gebäude ({k})')); stat['gebaeude'] += 1
    feats = [{'type': 'Feature', 'geometry': mapping(P.proj.zu_ll(g)), 'properties': {'kat': k, 'klasse': bez, 'quelle': 'OSM'}}
             for g, k, bez in out]
    kz = {'flaechen': len(feats), 'aus_nutzungsflaechen': stat['nutzung'], 'aus_gebaeuden': stat['gebaeude'],
          'offenes_land_verworfen': stat['offen'], 'kategorien_ha': {k: round(sum(g.area for g, kk, _ in out if kk == k) / 1e4)
                                                                    for k in sorted({k for _, k, _ in out})}}
    return feats, kz
