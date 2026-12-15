"""Erreichbarkeit der Inseln: Reisezeit von jedem Wohnort zur nächsten Insel jeder Kategorie, je Verkehrsmittel und Uhrzeit.

Aufruf: python -m stadtsim.schritte.erreichbarkeit <stadt>   ->  daten/erreichbarkeit.json

Gerechnet wird mit R5 (r5py) auf dem OSM-Netz und, falls vorhanden, auf den echten Fahrplänen (GTFS, quellen.gtfs).
Geprüft wird die R5-Rechnung mit oev_stichprobe.py gegen den Fahrplan selbst.
- Wohnorte: Mittelpunkte eines Rasters (erreichbarkeit.raster_m) innerhalb der Wohninseln (daten/flaechen.json).
- Ziele: Rasterpunkte (erreichbarkeit.ziele_raster_m) innerhalb jeder Insel der Zielkategorien, dazu ein Punkt je Insel,
  damit auch kleine Inseln vorkommen. Erreicht ist eine Insel, sobald einer ihrer Punkte erreicht ist.
- ÖV: Median der Reisezeit über alle Abfahrten in einem Zeitfenster (erreichbarkeit.fenster_min) ab der Uhrzeit,
  inklusive Fußwegen zu und von den Haltestellen und Wartezeit. Fuß, Rad und Auto hängen nicht von der Uhrzeit ab.
- Auto: freie Fahrt nach Straßenklasse und Tempolimit, ohne Stau. Parkplatzsuche und Fußweg zum Auto fehlen.
"""
import datetime, json, sys, zipfile, csv, io
import numpy as np
import geopandas as gpd
import shapely
from shapely.geometry import shape, Point
from stadtsim.profil import aus_argv

P = aus_argv()
E = P['erreichbarkeit']
KATS = E['kategorien']
MAXMIN = E['max_min']


def gtfs_dateien():
    return [P.pfad(g) for g in P['quellen'].get('gtfs', []) if P.pfad(g).exists()]


def gtfs_zeitraum(fn):
    """Erster und letzter Tag, an dem der Feed Fahrten hat (calendar.txt und calendar_dates.txt)."""
    tage = []
    with zipfile.ZipFile(fn) as z:
        namen = set(z.namelist())
        if 'calendar.txt' in namen:
            for r in csv.DictReader(io.TextIOWrapper(z.open('calendar.txt'), 'utf-8-sig')):
                tage += [r['start_date'], r['end_date']]
        if 'calendar_dates.txt' in namen:
            for r in csv.DictReader(io.TextIOWrapper(z.open('calendar_dates.txt'), 'utf-8-sig')):
                if r['exception_type'] == '1': tage.append(r['date'])
    tage = sorted(tage)
    d = lambda s: datetime.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    return d(tage[0]), d(tage[-1])


def stichtage(feeds):
    """Werktag (Dienstag) und Sonntag. Fest im Profil oder: erster Dienstag eine Woche nach Beginn aller Feeds."""
    if E.get('stichtag'):
        di = datetime.date.fromisoformat(E['stichtag'])
    else:
        beginn = max([gtfs_zeitraum(f)[0] for f in feeds], default=datetime.date.fromisoformat(E['stichtag_ohne_gtfs']))
        di = beginn + datetime.timedelta(days=7)
        while di.weekday() != 1: di += datetime.timedelta(days=1)
    so = di + datetime.timedelta(days=(6 - di.weekday()) % 7)
    return {'werktag': di, 'sonntag': so}


def raster_in(geoms_m, schritt):
    """Rasterpunkte (Meter) im Abstand `schritt` innerhalb der Flächen; je Fläche mindestens ein Punkt."""
    u = shapely.union_all([shapely.make_valid(g) for g in geoms_m])   # Inselränder können sich selbst schneiden
    x0, y0, x1, y1 = u.bounds
    xs = np.arange(np.floor(x0 / schritt) * schritt + schritt / 2, x1, schritt)
    ys = np.arange(np.floor(y0 / schritt) * schritt + schritt / 2, y1, schritt)
    gx, gy = np.meshgrid(xs, ys)
    pts = shapely.points(gx.ravel(), gy.ravel())
    return pts[shapely.contains(u, pts)]


# --- Wohnorte und Ziele ---
fl = P.json('daten', 'flaechen.json')
poly = lambda a: P.proj.zu_m(shapely.Polygon([(lo, la) for la, lo in a['rings'][0]], [[(lo, la) for la, lo in r] for r in a['rings'][1:]]))
wohn = [poly(a) for a in fl if a['cat'] == 'wohnen']
R = E['raster_m']
herk = raster_in(wohn, R)
herk_ll = [P.proj.ll(p.x, p.y) for p in herk]
print(len(herk), 'Wohnorte (Raster', R, 'm)')

ziele, ziel_insel, ziel_kat = [], [], []
for a in fl:
    if a['cat'] not in KATS: continue
    g = poly(a)
    pts = list(raster_in([g], E['ziele_raster_m'])) + [g.representative_point()]
    for p in pts:
        ziele.append(p); ziel_insel.append(a['id']); ziel_kat.append(a['cat'])
print(len(ziele), 'Zielpunkte in', len(set(ziel_insel)), 'Inseln')

zu_gdf = lambda pts, ab: gpd.GeoDataFrame({'id': range(ab, ab + len(pts))}, geometry=[P.proj.zu_ll(p) for p in pts], crs=4326)
# Wichtig: r5py setzt die Reisezeit auf 0, wo from_id == to_id (es nimmt dann denselben Punkt an). Darum bekommen die Ziele
# einen eigenen Nummernbereich ab ZIEL0, getrennt von den Wohnorten.
ZIEL0 = len(herk)
O, D = zu_gdf(herk, 0), zu_gdf(ziele, ZIEL0)
ziel_kat = np.array(ziel_kat)

# --- Netz ---
from r5py import TravelTimeMatrix, TransportMode
from stadtsim.r5 import netz
feeds = gtfs_dateien()
tage = stichtage(feeds)
net = netz(P, feeds)
print('Netz:', 'OSM' + (' + GTFS ' + ', '.join(f.name for f in feeds) if feeds else ' (ohne Fahrplan)'), '| Stichtage', tage)


HXY = np.array([[p.x, p.y] for p in herk]); ZXY = np.array([[p.x, p.y] for p in ziele])


def plausibel(df, modus):
    """Zu Fuß kann niemand schneller als 1,5 m/s sein (plus 150 m Spielraum für die Anbindung ans Wegenetz).
    Mehr als 0,5 % Verstöße deuten auf einen Rechenfehler hin (so wurde ein Fehler mit gleichen Kennungen gefunden)."""
    if modus != 'WALK': return
    d = df.dropna(subset=['travel_time'])
    a, b = d['from_id'].to_numpy(), d['to_id'].to_numpy() - ZIEL0
    dist = np.hypot(*(HXY[a] - ZXY[b]).T)
    bad = dist > 150 + d['travel_time'].to_numpy() * 60 * 1.5
    print(f'Plausibilität {modus}: {bad.sum()} von {len(d)} Paaren zu schnell')
    if bad.mean() > 0.005: raise SystemExit(f'Plausibilitätsprüfung verletzt: {bad.sum()} Paare schneller als 1,5 m/s')


def naechste(df):
    """Reisezeitmatrix -> je Wohnort und Kategorie die kürzeste Zeit (Minuten, None = nicht in MAXMIN erreichbar)."""
    tt = df['travel_time'].to_numpy(float)
    M = np.full((len(herk), len(ziele)), np.nan)
    M[df['from_id'].to_numpy(), df['to_id'].to_numpy() - ZIEL0] = tt
    out = {}
    for k in KATS:
        sp = M[:, ziel_kat == k]
        m = np.nanmin(np.where(np.isnan(sp), np.inf, sp), axis=1)
        out[k] = [None if not np.isfinite(v) or v > MAXMIN else int(v) for v in m]
    return out


werte, zeiten = {}, {}
for modus in E['modi']:
    if modus == 'TRANSIT' and not feeds:
        print('ÖV übersprungen: kein GTFS-Feed (quellen.gtfs)'); continue
    if modus == 'TRANSIT':
        werte[modus] = {}
        for tag, uhrzeiten in E['zeiten'].items():
            for u in uhrzeiten:
                h, m = map(int, u.split(':'))
                ab = datetime.datetime.combine(tage[tag], datetime.time(h, m))
                df = TravelTimeMatrix(net, origins=O, destinations=D, snap_to_network=True, departure=ab,
                                      departure_time_window=datetime.timedelta(minutes=E['fenster_min']),
                                      transport_modes=[TransportMode.TRANSIT, TransportMode.WALK],
                                      max_time=datetime.timedelta(minutes=MAXMIN))
                werte[modus][f'{tag} {u}'] = naechste(df)
                print(modus, tag, u, 'fertig')
    else:
        ab = datetime.datetime.combine(tage['werktag'], datetime.time(12, 0))
        df = TravelTimeMatrix(net, origins=O, destinations=D, snap_to_network=True, departure=ab,
                              transport_modes=[TransportMode[modus]], max_time=datetime.timedelta(minutes=MAXMIN))
        plausibel(df, modus)
        werte[modus] = {'immer': naechste(df)}
        print(modus, 'fertig')

out = {'raster_m': R, 'kategorien': KATS, 'max_min': MAXMIN,
       'zellen': [[round(la, 5), round(lo, 5)] for lo, la in herk_ll],
       'stichtage': {k: v.isoformat() for k, v in tage.items()} if feeds else None,
       'gtfs': [f.name for f in feeds], 'werte': werte}
json.dump(out, open(P.daten('erreichbarkeit.json'), 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
for modus, z in werte.items():
    for zeit, kk in z.items():
        print(f'{modus:8} {zeit:14}', ' '.join(f'{k} {np.median([v if v is not None else MAXMIN for v in kk[k]]):3.0f} min' for k in KATS))
