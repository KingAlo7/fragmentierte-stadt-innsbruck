"""Reisezeitmatrizen zwischen Verkehrszellen für Fuß, Rad, Auto und Öffis (R5 auf OSM-Netz und GTFS-Fahrplan).

Aufruf: python -m stadtsim.schritte.reisezeiten <stadt>   ->  daten/reisezeiten.npz

Zellen: Raster ([verkehr_zellen].raster_m) über alle Orte der Tagespläne (Wohnungen, Betriebe); Bezugspunkt ist der
Schwerpunkt der Orte in der Zelle. Ergebnis: zellen (x, y in km, lon, lat), je Verkehrsmittel eine Matrix in Minuten
(uint16, 65535 = nicht erreichbar in max_min). Öffis: Median über ein Abfahrtsfenster ab der Morgenspitze, inklusive Zu-
und Abgang zu Fuß und Wartezeit. Auto: freie Fahrt (Stau kommt aus der Verkehrssimulation, Phase D3).
"""
import datetime, json, time, tomllib
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd
from pyproj import Transformer
from stadtsim.profil import aus_argv
from stadtsim.r5 import netz, gtfs_dateien, stichtage

P = aus_argv()
V = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'mobilitaet.toml', 'rb'))['verkehr_zellen']
T0 = time.time()
log = lambda *a: print(f'[{time.time() - T0:5.0f}s]', *a, flush=True)
pl = pd.read_parquet(P.daten('plaene.parquet'), columns=['lon', 'lat'])
pl = pl.dropna().drop_duplicates()
proj = Transformer.from_crs(4326, P.proj.epsg or 3035, always_xy=True)
x, y = proj.transform(pl['lon'].to_numpy(), pl['lat'].to_numpy())
R = V['raster_m']
ix, iy = np.floor(np.asarray(x) / R).astype(np.int64), np.floor(np.asarray(y) / R).astype(np.int64)
df = pd.DataFrame({'ix': ix, 'iy': iy, 'x': x, 'y': y, 'lon': pl['lon'].to_numpy(), 'lat': pl['lat'].to_numpy()})
z = df.groupby(['ix', 'iy']).agg(x=('x', 'mean'), y=('y', 'mean'), n=('x', 'size')).reset_index()
inv = Transformer.from_crs(P.proj.epsg or 3035, 4326, always_xy=True)
z['lon'], z['lat'] = inv.transform(z['x'].to_numpy(), z['y'].to_numpy())
log(len(z), 'Verkehrszellen (Raster', R, 'm) aus', len(pl), 'Orten')

pts = gpd.GeoDataFrame({'id': np.arange(len(z))}, geometry=gpd.points_from_xy(z['lon'], z['lat']), crs=4326)
feeds = gtfs_dateien(P)
tag = stichtage(P, feeds)['werktag']
tn = netz(P, feeds)
log('Netz geladen', len(feeds), 'Fahrpläne, Stichtag', tag)
from r5py import TravelTimeMatrix, TransportMode
matrizen = {}
start = datetime.datetime.combine(tag, datetime.time(*V['abfahrt']))
for name, modi in (('fuss', [TransportMode.WALK]), ('rad', [TransportMode.BICYCLE]), ('auto', [TransportMode.CAR]),
                   ('oev', [TransportMode.TRANSIT, TransportMode.WALK])):
    if name == 'oev' and not feeds: continue
    kw = dict(origins=pts, destinations=pts, transport_modes=modi, departure=start, max_time=datetime.timedelta(minutes=V['max_min']),
              speed_walking=V['geh_kmh'], speed_cycling=V['rad_kmh'], max_bicycle_traffic_stress=V['rad_stress_max'])
    if name == 'oev': kw['departure_time_window'] = datetime.timedelta(minutes=V['fenster_min'])
    t = TravelTimeMatrix(tn, **kw)
    t = pd.DataFrame(t)
    m = np.full((len(z), len(z)), 65535, dtype=np.uint16)
    ok = t['travel_time'].notna().to_numpy()
    m[t['from_id'].to_numpy()[ok], t['to_id'].to_numpy()[ok]] = np.minimum(t['travel_time'].to_numpy()[ok], 65534).astype(np.uint16)
    np.fill_diagonal(m, np.where(np.diag(m) == 65535, 0, np.diag(m)))
    matrizen[name] = m
    erreicht = (m < 65535).mean()
    log(f'{name}: {erreicht:.0%} der Paare erreichbar, Median {np.median(m[m < 65535]):.0f} min')
np.savez_compressed(P.daten('reisezeiten.npz'), zellen=z[['x', 'y', 'lon', 'lat', 'n', 'ix', 'iy']].to_numpy(float), raster_m=R,
                    stichtag=str(tag), **matrizen)
log('gespeichert')
