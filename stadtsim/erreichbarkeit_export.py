"""Export für die Ansicht Erreichbarkeit: Reisezeiten zwischen den Verkehrszellen und wichtige Einrichtungen.

reisezeiten.bin.gz (gzip): b'SSR1', u32 Länge des Kopfes, Kopf (JSON), Auffüllung auf 4 Byte, dann je Verkehrsmittel die
Matrix Zellen × Zellen als u1 (Minuten, 255 = nicht erreichbar) in der Reihenfolge kopf['modi'].
Kopf: zellen [[lon, lat]] (Schwerpunkt der Orte), quadrate [[lon, lat] × 4] (Rasterzelle), raster_m, stichtag, modi, binnen_min (Wege innerhalb einer Zelle), einrichtungen
[[kategorie, name, lon, lat, zelle]].
"""
import gzip, json, tomllib
from pathlib import Path
import numpy as np, pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

MODI = [('fuss', 'zu Fuß'), ('rad', 'Rad'), ('oev', 'Öffis'), ('auto', 'Auto')]


def export(P, ziel, einrichtungen_kategorien):
    z = np.load(P.daten('reisezeiten.npz'))
    zellen = z['zellen']
    modi = [(k, t) for k, t in MODI if k in z.files]
    mob = tomllib.load(open(Path(__file__).resolve().parent / 'vorgaben' / 'mobilitaet.toml', 'rb'))['verkehrsmittel']
    G = tomllib.load(open(Path(__file__).resolve().parent / 'vorgaben' / 'gebaeude.toml', 'rb'))
    b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['typ', 'name', 'lon', 'lat'])
    b['kategorie'] = b['typ'].map({k: v[0] for k, v in G['kategorien'].items()})
    b = b[b['kategorie'].isin(einrichtungen_kategorien)]
    baum = cKDTree(np.column_stack([zellen[:, 2], zellen[:, 3] * 1.0]))
    xy = np.column_stack([b['lon'], b['lat']])
    b['zelle'] = baum.query(xy)[1] if len(b) else []
    R = float(z['raster_m']); inv = Transformer.from_crs(P.proj.epsg or 3035, 4326, always_xy=True)
    ix, iy = zellen[:, 5], zellen[:, 6]
    ex = np.stack([ix, ix + 1, ix + 1, ix], 1) * R; ey = np.stack([iy, iy, iy + 1, iy + 1], 1) * R
    elon, elat = inv.transform(ex, ey)
    kopf = {'zellen': [[round(float(x), 5), round(float(y), 5)] for x, y in zellen[:, 2:4]], 'raster_m': int(R),
            'quadrate': [[[round(float(a), 5), round(float(b), 5)] for a, b in zip(lo, la)] for lo, la in zip(elon, elat)],
            'stichtag': str(z['stichtag']), 'modi': [[k, t] for k, t in modi],
            'binnen_min': {k: mob['binnen_min'].get(k, 5) for k, _ in modi},
            'einrichtungen': [[k, n if isinstance(n, str) else '', round(float(x), 5), round(float(y), 5), int(c)]
                              for k, n, x, y, c in zip(b['kategorie'], b['name'], b['lon'], b['lat'], b['zelle'])]}
    kb = json.dumps(kopf, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    teile = [b'SSR1', np.uint32(len(kb)).tobytes(), kb, b'\0' * ((-len(kb)) % 4)]
    for k, _ in modi:
        m = z[k].astype(np.int64)
        teile.append(np.where(m >= 65535, 255, np.minimum(m, 254)).astype(np.uint8).tobytes())
    with open(ziel, 'wb') as f:
        f.write(gzip.compress(b''.join(teile), 6, mtime=0))
    return {'zellen': len(zellen), 'einrichtungen': len(b)}
