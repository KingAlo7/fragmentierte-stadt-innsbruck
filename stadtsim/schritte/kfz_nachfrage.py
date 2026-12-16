"""Kfz-Fahrten für die Verkehrssimulation: jede Autofahrt der Tagespläne mit Start- und Zielknoten im Straßennetz.

Aufruf: python -m stadtsim.schritte.kfz_nachfrage <stadt>   ->  daten/kfz_fahrten.parquet
    id, person, von, nach (Knoten-IDs), abfahrt_s (Sekunden ab Mitternacht), art (binnen, ein, aus)

- Fahrten mit Verkehrsmittel auto (Lenker; Mitfahrer bringen kein Fahrzeug mit).
- Orte im Gebiet: nächster Knoten des Netzes, der nicht nur an Autobahnen liegt.
- Wege über die Gebietsgrenze: zuerst eine Umlandzone als Herkunft bzw. Ziel außen (Einwohner · exp(-beta · km bis zum
  Ort im Gebiet), [umland].pendel_beta_km; Zonen jenseits der Staatsgrenze mit [umland].grenze_faktor; je Person eine
  Zone), dann Ein- bzw. Ausfahrt nach der Gesamtfahrzeit Zone–Rand–Ort (stadtsim.anbindung, [anbindung]).
Durchgangsverkehr (Rand zu Rand) ergänzt der Schritt verkehr_sim aus den Zählstellen an der Autobahn (Kordonzählung).
"""
import tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
from stadtsim import umland
from stadtsim.anbindung import Anbindung
from stadtsim.umland import zu3035
from stadtsim.profil import aus_argv

P = aus_argv()
_vt = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'verkehr.toml', 'rb'))
V, U = _vt['verkehr_sim'], _vt['umland']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'kfz_nachfrage')])
K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
w = pd.read_parquet(P.daten('wege.parquet'))
w = w[w['modus'] == 'auto'].reset_index(drop=True)
kx, ky = P.proj.xy(K['lon'].to_numpy(), K['lat'].to_numpy()); kx, ky = np.asarray(kx), np.asarray(ky)
# Anschlussknoten: nicht am Rand, an mindestens einer Strecke, die keine Autobahn (inkl. Rampe) ist
lokal = L[~L['klasse'].isin(['motorway', 'motorway_link', 'trunk_link'])]
ok = np.zeros(len(K), bool); ok[lokal['von']] = True; ok[lokal['nach']] = True; ok &= ~K['rand'].to_numpy()
idx_ok = np.flatnonzero(ok)
baum = cKDTree(np.column_stack([kx[idx_ok], ky[idx_ok]]))


def knoten(lon, lat):
    x, y = P.proj.xy(np.asarray(lon, float), np.asarray(lat, float))
    _, j = baum.query(np.column_stack([x, y]))
    return idx_ok[j]


# Umlandzonen als Herkunft bzw. Ziel außen (je Person eine Zone: Hin- und Rückweg eines Pendlers gehören zusammen)
Z = umland.zonen(P, U['radius_km'], U['zone_km'])
zx3, zy3 = Z['x'].to_numpy(), Z['y'].to_numpy()
zgew = Z['ew'].to_numpy(float) * np.where(Z['land'].to_numpy() == P.cfg.get('land'), 1.0, U['grenze_faktor'])
kx3, ky3 = (np.asarray(a) for a in zu3035.transform(K['lon'].to_numpy(), K['lat'].to_numpy()))
A = Anbindung(K, L, kx3, ky3, _vt['anbindung'], rng)


def zonen_waehlen(lon, lat):
    """Umlandzone für Wege, deren Ende im Gebiet bei (lon, lat) liegt: Einwohner · exp(-beta · km)."""
    x, y = (np.asarray(a) for a in zu3035.transform(np.asarray(lon, float), np.asarray(lat, float)))
    if not len(Z): return x, y   # keine Umlanddaten: Zone = Ort im Gebiet
    qx, qy = np.empty(len(x)), np.empty(len(x))
    for a in range(0, len(x), 5000):
        d = np.hypot(x[a:a + 5000, None] - zx3[None, :], y[a:a + 5000, None] - zy3[None, :]) / 1000
        z = np.argmax(np.log(zgew)[None, :] - U['pendel_beta_km'] * d + rng.gumbel(size=d.shape), axis=1)
        qx[a:a + 5000], qy[a:a + 5000] = zx3[z], zy3[z]
    return qx, qy


von = np.full(len(w), -1, np.int64); nach = np.full(len(w), -1, np.int64)
v_in = w['von_lon'].notna().to_numpy(); n_in = w['nach_lon'].notna().to_numpy()
von[v_in] = knoten(w.loc[v_in, 'von_lon'], w.loc[v_in, 'von_lat']); nach[n_in] = knoten(w.loc[n_in, 'nach_lon'], w.loc[n_in, 'nach_lat'])
ein = ~v_in & n_in; aus = v_in & ~n_in
grenz = ein | aus
if grenz.any():
    innen_lon = np.where(ein, w['nach_lon'], w['von_lon'])[grenz]; innen_lat = np.where(ein, w['nach_lat'], w['von_lat'])[grenz]
    pers = w['person'].to_numpy()[grenz]
    erste = pd.Series(np.arange(len(pers))).groupby(pers).transform('first').to_numpy()   # erster Grenzweg der Person
    qx, qy = zonen_waehlen(innen_lon[erste], innen_lat[erste])   # je Weg gezogen, aber nur der erste je Person zählt
    qx, qy = qx[erste], qy[erste]
    gi = np.flatnonzero(grenz); e_ = ein[gi]
    if e_.any(): von[gi[e_]] = A.einfahrt(nach[gi[e_]], qx[e_], qy[e_])
    if (~e_).any(): nach[gi[~e_]] = A.ausfahrt(von[gi[~e_]], qx[~e_], qy[~e_])
art = np.where(ein, 'ein', np.where(aus, 'aus', 'binnen'))
# Abfahrt in Sekunden, innerhalb der Minute gleichverteilt (sonst starten alle zur vollen Minute)
abf = (w['abfahrt_min'].clip(lower=0).to_numpy().astype(np.int64) * 60 + rng.integers(0, 60, len(w))).astype(np.int32)   # int16-Minuten erst erweitern (sonst Überlauf)
f = pd.DataFrame({'person': w['person'].to_numpy(), 'von': von, 'nach': nach, 'abfahrt_s': abf, 'art': art})
f = f[(f['von'] >= 0) & (f['nach'] >= 0) & (f['von'] != f['nach'])].sort_values('abfahrt_s').reset_index(drop=True)
f.insert(0, 'id', np.arange(len(f), dtype=np.int64))
f.to_parquet(P.daten('kfz_fahrten.parquet'), compression='zstd', index=False)
print(f"{len(f)} Kfz-Fahrten (" + ', '.join(f'{k} {v}' for k, v in f['art'].value_counts().items()) + ')')
