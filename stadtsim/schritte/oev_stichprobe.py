"""Stichprobe: R5-Reisezeiten gegen den Fahrplan selbst (Plan, Phase 2: „±2 min“).

Aufruf: python -m stadtsim.schritte.oev_stichprobe <stadt>   ->  daten/oev_stichprobe.json

Für zufällig gezogene Haltestellenpaare im Untersuchungsgebiet, die eine Linie ohne Umstieg verbindet, wird die
nächste direkte Fahrt nach einer zufälligen Uhrzeit unmittelbar aus stop_times.txt gelesen (eigene, von R5
unabhängige Rechnung). R5 startet 2 min vor deren Abfahrt an der Haltestelle (so bleibt Zeit für den Weg vom
Straßennetz zum Steig) und rechnet mit einer einzigen Abfahrtsminute; verglichen wird die Ankunftszeit.
R5 darf schneller sein (es kennt auch Umstiege und Fußwege), aber höchstens 2 min langsamer als die direkte Fahrt.
Das prüft Kalender, Zeitzone, Haltestellenanbindung und Wartezeit der R5-Rechnung. Die Fahrplanauskunft des
Verbunds rechnet mit denselben Daten; die Tabelle in der Ausgabe eignet sich zum Nachschlagen dort.
"""
import csv, datetime, io, json, random, zipfile
from collections import defaultdict
from stadtsim.profil import aus_argv

P = aus_argv()
E = P['erreichbarkeit']
N_PAARE = E.get('stichprobe_paare', 20)
TOL = E.get('stichprobe_toleranz_min', 2)
VORLAUF = 120   # Sekunden vor der planmäßigen Abfahrt
feeds = [P.pfad(g) for g in P['quellen'].get('gtfs', []) if P.pfad(g).exists()]
if not feeds: raise SystemExit('kein GTFS-Feed vorhanden')
tag = datetime.date.fromisoformat(E['stichtag'])
WT = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'][tag.weekday()]
ds = tag.strftime('%Y%m%d')
sek = lambda t: (lambda h, m, s: h * 3600 + m * 60 + s)(*map(int, t.split(':')))


def faehrt(z):
    """service_ids, die am Stichtag fahren."""
    r = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')) if n in z.namelist() else []
    on = {c['service_id'] for c in r('calendar.txt') if c['start_date'] <= ds <= c['end_date'] and c[WT] == '1'}
    for c in r('calendar_dates.txt'):
        if c['date'] == ds: (on.add if c['exception_type'] == '1' else on.discard)(c['service_id'])
    return on


rnd = random.Random(E.get('seed', 1))
kandidaten = []   # (Feed, Linie, Halt A, Halt B, Abfahrt Sekunden)
fahrten = defaultdict(list)   # (A, B) -> [(ab, an)]
halte = {}
for fn in feeds:
    z = zipfile.ZipFile(fn)
    r = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig'))
    on = faehrt(z)
    for s in r('stops.txt'):
        if s.get('stop_lat') and P.im_gebiet(float(s['stop_lat']), float(s['stop_lon'])):
            halte[s['stop_id']] = (float(s['stop_lat']), float(s['stop_lon']), s['stop_name'])
    linie = {t['trip_id']: t['route_id'] for t in r('trips.txt') if t['service_id'] in on}
    namen = {x['route_id']: x['route_short_name'] or x['route_long_name'] for x in r('routes.txt')}
    lauf = defaultdict(list)
    for st in r('stop_times.txt'):
        if st['trip_id'] in linie and st['stop_id'] in halte and st['departure_time']:
            lauf[st['trip_id']].append((int(st['stop_sequence']), st['stop_id'], sek(st['departure_time']), sek(st['arrival_time'])))
    for tid, L in lauf.items():
        L.sort()
        for i in range(len(L)):
            for j in range(i + 1, len(L)):
                fahrten[(L[i][1], L[j][1])].append((L[i][2], L[j][3], namen[linie[tid]]))
paare = [k for k, v in fahrten.items() if k[0] != k[1] and halte[k[0]][2] != halte[k[1]][2] and len(v) >= 10]
rnd.shuffle(paare)
auswahl = []
for a, b in paare:
    ab = rnd.randrange(6 * 3600, 20 * 3600, 60)
    naechste = [(an, ab_, l) for ab_, an, l in fahrten[(a, b)] if ab_ >= ab]
    if not naechste: continue
    an, ab_f, l = min(naechste)
    if an - ab > 90 * 60: continue
    auswahl.append((a, b, ab, an, ab_f, l))
    if len(auswahl) == N_PAARE: break

import geopandas as gpd, shapely
from r5py import TravelTimeMatrix, TransportMode
from stadtsim.r5 import netz
net = netz(P, feeds)
out, ok = [], 0
for a, b, ab, an, ab_f, l in auswahl:
    pt = lambda s: shapely.Point(halte[s][1], halte[s][0])
    O = gpd.GeoDataFrame({'id': [0]}, geometry=[pt(a)], crs=4326); D = gpd.GeoDataFrame({'id': [1]}, geometry=[pt(b)], crs=4326)
    ab = ab_f - VORLAUF
    t0 = datetime.datetime.combine(tag, datetime.time()) + datetime.timedelta(seconds=ab)
    tt = TravelTimeMatrix(net, origins=O, destinations=D, departure=t0, departure_time_window=datetime.timedelta(minutes=1),
                          transport_modes=[TransportMode.TRANSIT, TransportMode.WALK], max_time=datetime.timedelta(minutes=120))
    r5 = tt['travel_time'].iloc[0]
    fp = (an - ab) / 60
    gut = r5 == r5 and r5 <= fp + TOL
    ok += int(gut)
    out.append({'von': halte[a][2], 'nach': halte[b][2], 'linie': l, 'ab': t0.strftime('%H:%M'), 'fahrt_ab': (t0 + datetime.timedelta(seconds=VORLAUF)).strftime('%H:%M'),
                'fahrplan_min': round(fp, 1), 'r5_min': None if r5 != r5 else int(r5), 'ok': bool(gut)})
    print(f"{'✓' if gut else '✗'} {t0:%H:%M} {halte[a][2][:28]:28} → {halte[b][2][:28]:28} Linie {l:4} Fahrplan {fp:5.1f} min, R5 {r5}")
json.dump({'stichtag': tag.isoformat(), 'toleranz_min': TOL, 'paare': out, 'ok': ok, 'n': len(out)},
          open(P.daten('oev_stichprobe.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f'{ok} von {len(out)} innerhalb von {TOL} min')
