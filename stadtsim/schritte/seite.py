"""Baut die Karte (eine HTML-Datei mit allen Daten) aus stadtsim/vorlage.html und den Daten der Stadt.

Aufruf: python -m stadtsim.schritte.seite <stadt>   ->  seite.ausgabe im Stadtprofil (Innsbruck: index.html im Wurzelverzeichnis)
"""
import json, os
from pathlib import Path
from shapely.geometry import shape, Point
from stadtsim.profil import aus_argv

P = aus_argv()
H = Path(__file__).resolve().parent.parent
rd = lambda p: open(p, encoding='utf8').read()
D = lambda name: rd(P.daten(name))
c = P.json('inhalte.json') if P.pfad('inhalte.json').exists() else {'areas': [], 'points': [], 'barriers': {}, 'flows': []}   # handgeschriebene Inhalte (optional)
dorf = P.json('daten', 'doerfer.json') if P.daten('doerfer.json').exists() else []
# Flächen: automatisch aus den Daten abgeleitet (inseln.py)
c['areas'] = P.json('daten', 'flaechen.json')
# Beschriftung: knapp oberhalb der Hauptfläche jedes Dorfs; feste Lage aus texte.toml
lab = dict(P.texte.get('beschriftung', {}).get('doerfer', {}))
for a in dorf:
    if a['name'] in lab or '(' in a['name']: continue
    la = sum(p[0] for p in a['coords']) / len(a['coords']); lo = sum(p[1] for p in a['coords']) / len(a['coords'])
    lab[a['name']] = [round(la + 0.0048, 4), round(lo, 4)]
J = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':'))
data = "const AREAS=" + J(c["areas"]) + ";\nconst AREAS_W=" + D("flaechen_wohnen.json") + ";\nconst POINTS=" + J(c['points']) + ";\nconst EXTRA_LABELS=" + J(lab) + ";\nconst BARRIER_INFO=" + J(c['barriers']) + ";\n"
heat = P.json('daten', 'heat.json')
S = P['seite']
s_, w_, n_, e_ = P.bbox
stadt = {'kern': P['kernstadt'], 'kern_stadtteil': P['kernstadt_stadtteil'],
         'max_bounds': S.get('max_bounds') or [[s_ - .05, w_ - .1], [n_ + .05, e_ + .1]],
         'start_bounds': S.get('start_bounds') or [[s_, w_], [n_, e_]], 'start_mitte': S.get('start_mitte') or [(s_ + n_) / 2, (w_ + e_) / 2],
         'beschriftung': {k: v for k, v in P.texte.get('beschriftung', {}).items() if k != 'doerfer'},
         'zaehlstellen_notiz': P.texte.get('zaehlstellen_notiz', {})}
rep = {'__TITEL__': S.get('titel') or f"Fragmentierte Stadt {P['name']}", '__STADT__': J(stadt),
       '__BOUNDARIES__': D('boundaries.geojson'), '__LINES__': D('lines.geojson'),
       '__HEAT__': J(heat), '__TRAFFIC__': D('traffic.json') if P.daten('traffic.json').exists() else '[]', '__NET__': D('netz.json'), '__DATA__': data,
       '__SIGMA__': str(heat['sigma_m']), '__OSMDATE__': heat.get('date', ''),
       '__R2__': str(P.json('daten', 'netz.json')['meta']['r2'] or 'n. v. (nicht kalibriert)').replace('.', ',')}
# Flächenwidmung für die Karte (ohne allgemeine Sonderflächen wie Parkplätze/Grünanlagen) + Einkaufszentren-Zonen
Z = P.json('daten', 'widmung.geojson') if P.daten('widmung.geojson').exists() else {'features': []}
GEMN = {v['gkz']: k for k, v in json.load(open(P.pfad(P['quellen']['gemeinden_statistik']), encoding='utf8')).items()}
zf = [f for f in Z['features'] if f['properties']['kat'] != 'sonder']
for f in zf: f['properties']['gname'] = GEMN.get(str(f['properties']['gem']), '')
if P.daten('einkaufszentren.geojson').exists():
    for f in P.json('daten', 'einkaufszentren.geojson')['features']:
        p = f['properties']
        if p.get('OBJEKT') in ('EKZKZ', 'EKZSR'):
            zf.append({'type': 'Feature', 'geometry': f['geometry'], 'properties': {'kat': 'ekz', 'w': p.get('OBJEKTBEZEICHNUNG'), 'f': '', 'gname': GEMN.get(str(p.get('GEMNR')), '')}})
rep['__ZONING__'] = J({'type': 'FeatureCollection', 'features': zf})
rep['__ERREICH__'] = D('erreichbarkeit.json') if P.daten('erreichbarkeit.json').exists() else 'null'
s = rd(H / 'vorlage.html')
for k, v in rep.items(): s = s.replace(k, v)
ziel = (P.ordner / S['ausgabe']).resolve()
open(ziel, 'w', encoding='utf8', newline='\n').write(s)
print(ziel.name, len(s) // 1024, 'KB')
