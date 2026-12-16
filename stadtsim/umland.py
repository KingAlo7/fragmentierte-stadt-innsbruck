"""Umlandzonen: Bevölkerung außerhalb des Untersuchungsgebiets, zusammengefasst zu Zonen (für Regional- und Pendlerverkehr).

AT: Statistik Austria, 100-m-Raster; DE: Zensus 2022, 100-m-Gitter (beide in EPSG:3035, Zellecke unten links).
"""
import numpy as np, pandas as pd, pyarrow.parquet as pq
from pyproj import Transformer
from stadtsim.profil import STAEDTE

zu3035 = Transformer.from_crs(4326, 3035, always_xy=True)
vom3035 = Transformer.from_crs(3035, 4326, always_xy=True)
QUELLEN = (('AT', 'AT/bevoelkerung_100m.parquet'), ('DE', 'DE/gitter_einwohner.parquet'))


def mitte(P):
    import json
    m = P.pfad('modell', 'modell.json')
    meta = json.load(open(m, encoding='utf8')) if m.exists() else {}
    return meta.get('mitte') or [(P.bbox[1] + P.bbox[3]) / 2, (P.bbox[0] + P.bbox[2]) / 2]


def zonen(P, radius_km, zone_km):
    """Zonen mit Spalten land, ew, x, y (EPSG:3035, einwohnergewichteter Schwerpunkt), lon, lat."""
    mx, my = zu3035.transform(*mitte(P))
    R = radius_km * 1000
    s_, w_, n_, e_ = P.bbox
    teile = []
    for land, datei in QUELLEN:
        f = STAEDTE / '_national' / datei
        if not f.exists(): continue
        t = pq.read_table(f, columns=['n', 'e', 'einwohner'], filters=[('n', '>=', int(my - R)), ('n', '<=', int(my + R)),
                                                                       ('e', '>=', int(mx - R)), ('e', '<=', int(mx + R))]).to_pandas()
        teile.append(t.rename(columns={'einwohner': 'ew'}).assign(land=land))
    if not teile: return pd.DataFrame(columns=['land', 'ew', 'x', 'y', 'lon', 'lat'])
    r = pd.concat(teile, ignore_index=True)
    r = r[np.hypot(r['e'] + 50 - mx, r['n'] + 50 - my) <= R]
    lon, lat = vom3035.transform(r['e'].to_numpy() + 50.0, r['n'].to_numpy() + 50.0)
    r = r[~((lat >= s_) & (lat <= n_) & (lon >= w_) & (lon <= e_))]
    Z = zone_km * 1000
    r = r.assign(zx=(r['e'] // Z).astype(int), zy=(r['n'] // Z).astype(int), xe=(r['e'] + 50) * r['ew'], ye=(r['n'] + 50) * r['ew'])
    z = r.groupby(['land', 'zx', 'zy'])[['ew', 'xe', 'ye']].sum().reset_index()
    z = z[z['ew'] > 0].reset_index(drop=True)
    z['x'] = z['xe'] / z['ew']; z['y'] = z['ye'] / z['ew']
    z['lon'], z['lat'] = vom3035.transform(z['x'].to_numpy(), z['y'].to_numpy())
    return z[['land', 'ew', 'x', 'y', 'lon', 'lat']]
