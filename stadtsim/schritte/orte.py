"""Ortsteil-/Ortsnamen (place=*) aus dem OSM-Auszug.  Aufruf: python -m stadtsim.schritte.orte <stadt>  ->  daten/orte.json"""
import osmium, json
from stadtsim.profil import aus_argv
P = aus_argv()
R = {'city': 0, 'town': 1, 'village': 2, 'suburb': 3, 'quarter': 4, 'neighbourhood': 5, 'hamlet': 6, 'isolated_dwelling': 9, 'locality': 8}
out = []
class H(osmium.SimpleHandler):
    def node(s, n):
        p = n.tags.get('place'); nm = n.tags.get('name')
        if p in R and nm and P.im_gebiet(n.location.lat, n.location.lon):
            out.append({'name': nm, 'place': p, 'rank': R[p], 'lat': n.location.lat, 'lon': n.location.lon})
H().apply_file(str(P.osm_pbf))
json.dump(out, open(P.daten('orte.json'), 'w', encoding='utf8'), ensure_ascii=False)
print(len(out), 'Orte')
