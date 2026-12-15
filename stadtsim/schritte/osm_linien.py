"""Linien aus dem OSM-Auszug der Stadt als Overpass-ähnliches JSON (Wege mit Tags und Geometrie).

Aufruf: python -m stadtsim.schritte.osm_linien <stadt> strassen|barrieren
  strassen  -> roh/strassen.json:  alle Straßen mit Straßennummer (ref), für die Zuordnung der Zählstellen
  barrieren -> roh/barrieren.json: Autobahnen (verkehr.autobahnen), Flüsse (barrieren.fluesse) und
                                   Bahnstrecken (railway=rail, usage in barrieren.bahn_usage), ohne Tunnel, für lines.py

Ersetzt die früheren Overpass-Exporte. Die Wege kommen aus demselben Auszug wie alle anderen OSM-Daten,
haben also denselben Datenstand. Ausgewählt werden Wege mit mindestens einem Knoten im Untersuchungsgebiet,
wie bei einer Overpass-Abfrage mit Bounding Box.
"""
import json, sys
import osmium
from stadtsim.profil import aus_argv

P = aus_argv()
art = sys.argv[2]
AB = set(P['verkehr']['autobahnen'])
BA = P.cfg.get('barrieren', {})
FL, BU = set(BA.get('fluesse', [])), set(BA.get('bahn_usage', ['main']))


def gewaehlt(t):
    # Straße oder Bahn im Tunnel ist keine Barriere. Bei Flüssen zählt das Tunnel-Tag nicht: der Inn ist in OSM
    # (Stand 12/2026) auf weiten Strecken fälschlich als tunnel=culvert erfasst.
    if art == 'barrieren' and 'waterway' not in t and t.get('tunnel', 'no') != 'no': return False
    if art == 'strassen':
        return 'highway' in t and 'ref' in t
    if t.get('highway') == 'motorway':
        return t.get('ref', '').replace(' ', '').split(';')[0] in AB
    if t.get('waterway') == 'river':
        return t.get('name') in FL
    return t.get('railway') == 'rail' and t.get('usage') in BU


class H(osmium.SimpleHandler):
    def __init__(s):
        super().__init__(); s.el = []

    def way(s, w):
        t = {k.k: k.v for k in w.tags}
        if not gewaehlt(t): return
        g = [{'lat': n.location.lat, 'lon': n.location.lon} for n in w.nodes if n.location.valid()]
        if len(g) < 2 or not any(P.im_gebiet(p['lat'], p['lon']) for p in g): return
        s.el.append({'type': 'way', 'id': w.id, 'tags': t, 'geometry': g})


h = H(); h.apply_file(str(P.osm_pbf), locations=True)
h.el.sort(key=lambda e: e['id'])
ziel = P.pfad('roh', art + '.json')
json.dump({'quelle': str(P['quellen']['osm_name']), 'elements': h.el}, open(ziel, 'w', encoding='utf8'), ensure_ascii=False)
print(art, len(h.el), 'Wege ->', ziel.name)
