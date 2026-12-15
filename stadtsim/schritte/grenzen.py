"""Gemeinde- und Stadtteilgrenzen aus dem OSM-Auszug (Datenadapter „osm_admin“).

Aufruf: python -m stadtsim.schritte.grenzen <stadt>   ->  daten/boundaries.geojson

Stadtprofil [gebiet.grenzen]:
  kernstadt_osm      OSM-Relation der Kernstadt (boundary=administrative, jede Ebene: auch Statutarstadt/kreisfreie Stadt)
  gemeinde_ebene     admin_level der Gemeinden (Vorgabe 8)
  stadtteil_ebene    admin_level der Stadtteile in der Kernstadt (z. B. 9 oder 10; leer = keine)
  nachbarn = true    alle Gemeinden, die an die Kernstadt grenzen
  dazu               weitere Gemeinden (OSM-Relationen), z. B. für einen Ring
Jede Grenze trägt ihre Herkunft (quelle = "OSM", osm_id). Format wie die bisherige boundaries.geojson.
"""
import json
import osmium
import shapely
from shapely.geometry import mapping
from shapely import wkb
from stadtsim.profil import aus_argv

P = aus_argv()
G = P['gebiet']['grenzen']
EB = str(G.get('gemeinde_ebene', 8)); ST = str(G.get('stadtteil_ebene', '') or '')
fab = osmium.geom.WKBFactory()
flaechen = {}   # osm_id -> (admin_level, name, Geometrie)
gkz = {}        # osm_id -> amtliche Gemeindekennziffer (AT: ref:at:gkz, DE: Gemeindeschlüssel)
ew = {}         # osm_id -> (Einwohner laut OSM-Tag, Quelle/Datum)


class H(osmium.SimpleHandler):
    def area(s, a):
        t = a.tags
        if a.from_way() or t.get('boundary') != 'administrative': return
        if t.get('admin_level') not in (EB, ST) and a.orig_id() != G['kernstadt_osm']: return   # Kernstadt auf jeder Ebene (Statutarstadt, kreisfreie Stadt)
        try: g = wkb.loads(fab.create_multipolygon(a), hex=True)
        except Exception: return
        flaechen[a.orig_id()] = (t.get('admin_level'), t.get('name'), g.buffer(0))
        gkz[a.orig_id()] = t.get('ref:at:gkz') or t.get('de:amtlicher_gemeindeschluessel') or ''
        ew[a.orig_id()] = (t.get('population'), t.get('source:population') or t.get('population:date') or '')


H().apply_file(str(P.osm_pbf), locations=True)
kern_id = G['kernstadt_osm']
if kern_id not in flaechen: raise SystemExit(f'Kernstadt (Relation {kern_id}) nicht vollständig im Auszug')
kern = flaechen[kern_id][2]
gem = [kern_id]
if G.get('nachbarn', True):
    nah = kern.buffer(0.0005)   # ~50 m: Grenzen teilen sich die Wege, Rundungen ausgleichen
    gem += sorted(i for i, (lv, _, g) in flaechen.items() if lv == EB and i != kern_id and g.intersects(nah)
                  and g.intersection(nah).area > 1e-8)
gem += [i for i in G.get('dazu', []) if i in flaechen and i not in gem]
feats = []
for i in gem:
    lv, nm, g = flaechen[i]
    feats.append({'type': 'Feature', 'properties': {'name': nm, 'kind': 'gemeinde', 'osm_id': i, 'gkz': gkz.get(i, ''), 'quelle': 'OSM',
                                                    'osm_einwohner': ew.get(i, (None, ''))[0], 'osm_einwohner_quelle': ew.get(i, (None, ''))[1]},
                  'geometry': mapping(g)})
if ST:
    for i, (lv, nm, g) in sorted(flaechen.items()):
        if lv == ST and kern.contains(g.representative_point()):
            feats.append({'type': 'Feature', 'properties': {'name': nm, 'kind': 'stadtteil', 'osm_id': i, 'quelle': 'OSM'},
                          'geometry': mapping(g)})
for f in feats:   # vereinfachen (~10 m) und runden wie die bisherigen Grenzen
    g = shapely.geometry.shape(f['geometry']).simplify(0.00012)
    g = shapely.MultiPolygon([g]) if g.geom_type == 'Polygon' else g
    f['geometry'] = json.loads(json.dumps(mapping(shapely.set_precision(g, 1e-5))))
json.dump({'type': 'FeatureCollection', 'features': feats}, open(P.daten('boundaries.geojson'), 'w', encoding='utf8'),
          ensure_ascii=False, separators=(',', ':'))
print(len(gem), 'Gemeinden:', ', '.join(flaechen[i][1] for i in gem), '|', sum(f['properties']['kind'] == 'stadtteil' for f in feats), 'Stadtteile')
