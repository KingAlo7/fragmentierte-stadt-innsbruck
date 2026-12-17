"""Wegenetz für Isochronen in der App: zu Fuß und mit dem Rad aus dem OSM-Auszug, Auto aus dem Straßennetz der Simulation.

wegenetz.bin.gz (gzip): b'SSW1', u32 Länge des Kopfes, Kopf (JSON), Auffüllung auf 4 Byte, dann in dieser Reihenfolge
  Fuß/Rad: knoten_lon, knoten_lat (i32, Mikrograd), kante_a, kante_b (u32, ungerichtet), kante_m (f32, Meter),
           kante_art (u8: 1 = zu Fuß, 2 = Rad, 3 = beides)
  Auto:    knoten_lon, knoten_lat (i32), kante_von, kante_nach (u32, gerichtet), kante_s (f32, Sekunden bei freier Fahrt),
           form_start (u32, Anfang der Linie je Kante in form_lon/lat, plus Endwert), form_lon, form_lat (i32)
Kopf: anzahlen der Arrays. Wege durch Wald oder über Wiesen gibt es nur, wo OSM einen Weg kennt.
"""
import gzip, json
import numpy as np, pandas as pd
import osmium

NICHT = {'construction', 'proposed', 'abandoned', 'raceway', 'bus_guideway', 'platform', 'corridor', 'elevator', 'via_ferrata', 'escape'}
AUTOBAHN = {'motorway', 'motorway_link', 'trunk', 'trunk_link'}
RAD_JA = {'primary', 'primary_link', 'secondary', 'secondary_link', 'tertiary', 'tertiary_link', 'unclassified', 'residential',
          'living_street', 'service', 'cycleway', 'track', 'road'}


def arten(t):
    """Bitmaske: 1 = zu Fuß, 2 = Rad."""
    h = t.get('highway')
    if not h or h in NICHT or t.get('area') == 'yes' or t.get('access') in ('private', 'no'): return 0
    fuss = h not in AUTOBAHN and t.get('foot') not in ('no', 'private')
    rad = (h in RAD_JA or t.get('bicycle') in ('yes', 'designated', 'permissive')) and t.get('bicycle') not in ('no', 'dismount', 'private') \
        and h not in AUTOBAHN and h != 'steps'
    if h in ('path', 'bridleway') and t.get('bicycle') not in ('no',) and t.get('mtb:scale', '0') in ('0', '1'): rad = rad or h == 'path'
    return (1 if fuss else 0) | (2 if rad else 0)


class Wege(osmium.SimpleHandler):
    def __init__(self, bbox):
        super().__init__(); self.bbox = bbox; self.kanten = []   # (osm_a, osm_b, lon_a, lat_a, lon_b, lat_b, art)

    def way(self, w):
        a = arten({t.k: t.v for t in w.tags})
        if not a: return
        s, wl, n, e = self.bbox
        knoten = [(nd.ref, nd.lon, nd.lat) for nd in w.nodes if nd.location.valid()]
        for (r1, x1, y1), (r2, x2, y2) in zip(knoten, knoten[1:]):
            if (s <= y1 <= n and wl <= x1 <= e) or (s <= y2 <= n and wl <= x2 <= e):
                self.kanten.append((r1, r2, x1, y1, x2, y2, a))


def export(P, pbf, ziel):
    h = Wege(P.bbox)
    h.apply_file(str(pbf), locations=True)
    k = pd.DataFrame(h.kanten, columns=['a', 'b', 'xa', 'ya', 'xb', 'yb', 'art'])
    ids = pd.Index(pd.unique(np.concatenate([k['a'].to_numpy(), k['b'].to_numpy()])))
    lon = pd.concat([pd.Series(k['xa'].to_numpy(), index=k['a']), pd.Series(k['xb'].to_numpy(), index=k['b'])])
    lat = pd.concat([pd.Series(k['ya'].to_numpy(), index=k['a']), pd.Series(k['yb'].to_numpy(), index=k['b'])])
    lon = lon[~lon.index.duplicated()].reindex(ids); lat = lat[~lat.index.duplicated()].reindex(ids)
    ia, ib = ids.get_indexer(k['a']), ids.get_indexer(k['b'])
    mx = 111320 * np.cos(np.radians(lat.mean()))
    m = np.hypot((k['xb'] - k['xa']) * mx, (k['yb'] - k['ya']) * 110574).to_numpy(np.float32)
    # Auto: gerichtetes Straßennetz der Verkehrssimulation, Fahrzeit bei freier Fahrt
    L = pd.read_parquet(P.daten('strassen_links.parquet'), columns=['von', 'nach', 'laenge_m', 'v_kmh', 'lon', 'lat'])
    K = pd.read_parquet(P.daten('strassen_knoten.parquet'), columns=['id', 'lon', 'lat']).sort_values('id')
    kpos = pd.Series(np.arange(len(K)), index=K['id'])
    form_n = L['lon'].map(len).to_numpy()
    form_start = np.concatenate([[0], np.cumsum(form_n)]).astype(np.uint32)
    teile = [
        np.round(lon.to_numpy() * 1e6).astype(np.int32), np.round(lat.to_numpy() * 1e6).astype(np.int32),
        ia.astype(np.uint32), ib.astype(np.uint32), m, k['art'].to_numpy(np.uint8),
        np.round(K['lon'].to_numpy() * 1e6).astype(np.int32), np.round(K['lat'].to_numpy() * 1e6).astype(np.int32),
        kpos.reindex(L['von']).to_numpy().astype(np.uint32), kpos.reindex(L['nach']).to_numpy().astype(np.uint32),
        (L['laenge_m'] / (L['v_kmh'].clip(lower=5) / 3.6)).to_numpy(np.float32), form_start,
        np.round(np.concatenate(L['lon'].to_list()) * 1e6).astype(np.int32), np.round(np.concatenate(L['lat'].to_list()) * 1e6).astype(np.int32),
    ]
    kopf = {'fuss_knoten': len(ids), 'fuss_kanten': len(k), 'auto_knoten': len(K), 'auto_kanten': len(L), 'auto_form': int(form_start[-1])}
    kb = json.dumps(kopf).encode()
    daten = [b'SSW1', np.uint32(len(kb)).tobytes(), kb, b'\0' * ((-len(kb)) % 4)]
    for t in teile:
        b_ = t.tobytes(); daten += [b_, b'\0' * ((-len(b_)) % 4)]
    with open(ziel, 'wb') as f:
        f.write(gzip.compress(b''.join(daten), 6, mtime=0))
    return {**kopf, 'fuss_km': round(float(m[(k['art'] & 1) > 0].sum()) / 1000), 'rad_km': round(float(m[(k['art'] & 2) > 0].sum()) / 1000)}
