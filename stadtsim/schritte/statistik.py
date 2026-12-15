"""Einwohner und Beschäftigte je Gemeinde (nationaler Datenadapter).

Aufruf: python -m stadtsim.schritte.statistik <stadt>   ->  daten/gemeinden_statistik.json

AT: Statistik Austria, Gemeindetabelle (staedte/_national/AT/statistik_austria_gemtab.csv, CC BY 4.0), jüngstes Jahr;
    zugeordnet über die Gemeindekennziffer (OSM ref:at:gkz in daten/boundaries.geojson).
Format wie bisher: {Gemeindename: {gkz, bev, unt, ast, besch, auspendler}}. Gemeinden ohne Treffer (z. B. jenseits der
Staatsgrenze) fehlen; die Schritte, die die Zahlen nutzen, lassen sie dann unskaliert.
"""
import csv, json
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
gem = [f['properties'] for f in P.json('daten', 'boundaries.geojson')['features'] if f['properties']['kind'] == 'gemeinde']
out, fehlt = {}, []
if P['land'] == 'AT':
    zeilen = list(csv.DictReader(open(STAEDTE / '_national' / 'AT' / 'statistik_austria_gemtab.csv', encoding='utf8'), delimiter=';'))
    jahr = max(z['JAHR'] for z in zeilen)
    T = {z['GCD']: z for z in zeilen if z['JAHR'] == jahr}
    for g in gem:
        z = T.get(g.get('gkz', ''))
        if not z: fehlt.append(g['name']); continue
        out[g['name']] = {'gkz': z['GCD'], 'bev': int(z['BEV_ABSOLUT']), 'unt': int(z['UNT']), 'ast': int(z['AST']),
                          'besch': int(z['BESCH_AST']), 'auspendler': z['AUSPENDLER'], 'jahr': int(jahr), 'quelle': 'Statistik Austria'}
else:
    fehlt = [g['name'] for g in gem]
# Rückfall: Einwohnerzahl aus dem OSM-Tag population (oft aus der amtlichen Statistik übernommen); Beschäftigte fehlen dann
for g in [g for g in gem if g['name'] in fehlt]:
    try: e = int(str(g.get('osm_einwohner') or '').replace('.', '').replace(' ', ''))
    except ValueError: continue
    out[g['name']] = {'gkz': g.get('gkz', ''), 'bev': e, 'besch': None, 'quelle': 'OSM population=*' + (f" ({g['osm_einwohner_quelle']})" if g.get('osm_einwohner_quelle') else '')}
    fehlt.remove(g['name'])
json.dump(out, open(P.daten('gemeinden_statistik.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=0)
print(len(out), 'Gemeinden mit Zahlen', ('| ohne: ' + ', '.join(fehlt)) if fehlt else '')
