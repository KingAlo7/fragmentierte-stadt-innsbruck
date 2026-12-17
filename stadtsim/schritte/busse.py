"""Linienbusse aus den Fahrplänen (GTFS) als Fahrzeuge im Straßennetz.

Aufruf: python -m stadtsim.schritte.busse <stadt>   ->  daten/kfz_bus.parquet (wie kfz_fahrten, art bus, lkw = 1)
                                                         daten/busse_pruefung.json

Jede Busfahrt (route_type 3 und 700–799) des Werktags-Stichtags wird in Abschnitte von Haltestelle zu Haltestelle zerlegt;
jeder Abschnitt ist eine Fahrt im Netz (kürzester Weg zwischen den Knoten der beiden Haltestellen, Abfahrt nach Fahrplan).
Busse sind schwere Fahrzeuge (2 Pkw-Einheiten) und zählen bei den Zählstellen zu den Fahrzeugen über 3,5 t. Fahrpläne, die
[busse].feeds_ohne nennt, bleiben außen vor (Bahnfahrplan: dort nur Schienenersatzverkehr, sonst doppelt). Ohne Fahrplan
(Freiburg) keine Busse.
"""
import csv, datetime, io, json, tomllib, zipfile
from pathlib import Path
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
from stadtsim.profil import aus_argv
from stadtsim import r5

P = aus_argv()
B = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'verkehr.toml', 'rb'))['busse']
K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
kx, ky = (np.asarray(a) for a in P.proj.xy(K['lon'].to_numpy(), K['lat'].to_numpy()))
lokal = L[~L['klasse'].isin(['motorway', 'motorway_link'])]
ok = np.zeros(len(K), bool); ok[lokal['von']] = True; ok[lokal['nach']] = True; ok &= ~K['rand'].to_numpy()
idx_ok = np.flatnonzero(ok); baum = cKDTree(np.column_stack([kx[idx_ok], ky[idx_ok]]))
s_, w_, n_, e_ = P.bbox

feeds = [f for f in r5.gtfs_dateien(P) if f.name not in B['feeds_ohne']]
tag = r5.stichtage(P, r5.gtfs_dateien(P))['werktag'] if feeds else None


def lesen(z, name, **kw):
    return pd.read_csv(io.TextIOWrapper(z.open(name), 'utf-8-sig'), dtype=str, **kw)


def sekunden(t):
    h, m, s = t.str.split(':', expand=True).astype(int).T.values
    return h * 3600 + m * 60 + s


teile, pruef = [], {'feeds': [f.name for f in feeds], 'stichtag': str(tag) if tag else None, 'fahrten_bus': 0}
for f in feeds:
    with zipfile.ZipFile(f) as z:
        namen = set(z.namelist())
        routes = lesen(z, 'routes.txt')
        rt = routes['route_type'].astype(int)
        bus = set(routes.loc[(rt == 3) | ((rt >= 700) & (rt <= 799)), 'route_id'])
        trips = lesen(z, 'trips.txt')
        trips = trips[trips['route_id'].isin(bus)]
        # Dienste am Stichtag (calendar.txt mit Wochentag und Zeitraum, calendar_dates.txt Ausnahmen)
        d = tag.strftime('%Y%m%d'); wt = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'][tag.weekday()]
        dienste = set()
        if 'calendar.txt' in namen:
            c = lesen(z, 'calendar.txt')
            dienste = set(c.loc[(c[wt] == '1') & (c['start_date'] <= d) & (c['end_date'] >= d), 'service_id'])
        if 'calendar_dates.txt' in namen:
            cd = lesen(z, 'calendar_dates.txt'); cd = cd[cd['date'] == d]
            dienste |= set(cd.loc[cd['exception_type'] == '1', 'service_id']); dienste -= set(cd.loc[cd['exception_type'] == '2', 'service_id'])
        trips = trips[trips['service_id'].isin(dienste)]
        stops = lesen(z, 'stops.txt', usecols=['stop_id', 'stop_lat', 'stop_lon'])
        sl = stops['stop_lat'].astype(float).to_numpy(); so = stops['stop_lon'].astype(float).to_numpy()
        m = 0.01
        drin = (sl > s_ - m) & (sl < n_ + m) & (so > w_ - m) & (so < e_ + m)
        stops = stops[drin]
        sx, sy = (np.asarray(a) for a in P.proj.xy(stops['stop_lon'].astype(float).to_numpy(), stops['stop_lat'].astype(float).to_numpy()))
        dist, j = baum.query(np.column_stack([sx, sy]))
        knoten = pd.Series(np.where(dist <= B['max_abstand_m'], idx_ok[j], -1), index=stops['stop_id'].to_numpy())
        tids = set(trips['trip_id'])
        st = []
        for teil in pd.read_csv(io.TextIOWrapper(z.open('stop_times.txt'), 'utf-8-sig'), dtype=str, chunksize=500_000,
                                usecols=['trip_id', 'departure_time', 'stop_id', 'stop_sequence']):
            st.append(teil[teil['trip_id'].isin(tids) & teil['stop_id'].isin(knoten.index)])
        st = pd.concat(st, ignore_index=True)
        st['k'] = knoten.reindex(st['stop_id']).to_numpy()
        st = st[st['k'] >= 0]
        st['seq'] = st['stop_sequence'].astype(int); st['ab'] = sekunden(st['departure_time'])
        st = st.sort_values(['trip_id', 'seq'])
        nx = st.groupby('trip_id')['k'].shift(-1)
        nseq = st.groupby('trip_id')['seq'].shift(-1)
        # Abschnitt zur nächsten Haltestelle im Gebiet (aufeinanderfolgend, auf verschiedenen Knoten)
        maske = nx.notna() & (nseq == st['seq'] + 1)
        abschnitt = st[maske].assign(nach=nx[maske].astype(np.int64))
        abschnitt = abschnitt[abschnitt['k'] != abschnitt['nach']]
        teile.append(pd.DataFrame({'von': abschnitt['k'].astype(np.int64).to_numpy(), 'nach': abschnitt['nach'].to_numpy(),
                                   'abfahrt_s': abschnitt['ab'].to_numpy()}))
        pruef['fahrten_bus'] += int(st['trip_id'].nunique())

fz = pd.concat(teile, ignore_index=True) if teile else pd.DataFrame(columns=['von', 'nach', 'abfahrt_s'])
fz['abfahrt_s'] = fz['abfahrt_s'].clip(0, 30 * 3600).astype(np.int32)
fz.insert(0, 'person', np.int64(-6)); fz['art'] = 'bus'; fz['lkw'] = np.uint8(1)
fz = fz.astype({'von': 'int64', 'nach': 'int64'})
fz.to_parquet(P.daten('kfz_bus.parquet'), index=False)
pruef.update(abschnitte=int(len(fz)), stufe='A (Fahrplan)')
json.dump(pruef, open(P.daten('busse_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"Busse: {pruef['fahrten_bus']} Busfahrten am {pruef['stichtag']} im Gebiet, {len(fz)} Abschnitte zwischen Haltestellen "
      f"({', '.join(pruef['feeds']) or 'kein Fahrplan'})")
