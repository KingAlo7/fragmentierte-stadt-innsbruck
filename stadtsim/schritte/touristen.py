"""Touristenverkehr mit dem Pkw: Übernachtungsgäste (An- und Abreise, Ausflüge) und Tagesgäste.

Aufruf: python -m stadtsim.schritte.touristen <stadt>   ->  daten/kfz_touristen.parquet (wie kfz_fahrten, art tourist)
                                                              daten/touristen_pruefung.json

Mengen aus der Beherbergungsstatistik der Kernstadt (staedte/<stadt>/tourismus.toml, Stufe A/B):
- Gäste je Nacht = Nächtigungen / 365, verteilt auf die Unterkünfte der Kernstadt (OSM: Hotel, Pension, Hostel,
  Ferienwohnung, Motel, Campingplatz; Gewicht = Arbeitsplätze als Maß der Größe).
- An- und Abreisen je Tag = Ankünfte / 365.
Verhalten (Stufe S, [touristen] in vorgaben/verkehr.toml): Anteil der Anreise mit dem Pkw, Personen je Pkw, Ausflüge mit
dem Pkw je Gast und Tag (Ziel im Gebiet: Sehenswürdigkeiten, Kultur, Gastronomie, Handel; ein Teil ins Umland), Tagesgäste
je Ankunft mit Ziel im Gebiet. Herkunft und Ziel außen über Umlandzonen und stadtsim.anbindung.
"""
import json, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
from stadtsim import umland
from stadtsim.anbindung import Anbindung
from stadtsim.umland import zu3035
from stadtsim.profil import aus_argv

P = aus_argv()
_vt = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'verkehr.toml', 'rb'))
T, U = _vt['touristen'], _vt['umland']
ZIELE = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'mobilitaet.toml', 'rb'))['ziele']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'touristen')])
tfile = P.pfad('tourismus.toml')
leer = pd.DataFrame({'person': pd.Series(dtype='int64'), 'von': pd.Series(dtype='int64'), 'nach': pd.Series(dtype='int64'),
                     'abfahrt_s': pd.Series(dtype='int32'), 'art': pd.Series(dtype='str')})
if not tfile.exists():
    leer.to_parquet(P.daten('kfz_touristen.parquet'), index=False)
    json.dump({'hinweis': 'keine Tourismuszahlen (tourismus.toml fehlt)'}, open(P.daten('touristen_pruefung.json'), 'w', encoding='utf8'))
    print('Touristen: keine Tourismuszahlen'); raise SystemExit
TZ = tomllib.load(open(tfile, 'rb'))

K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
kx, ky = (np.asarray(a) for a in zu3035.transform(K['lon'].to_numpy(), K['lat'].to_numpy()))
lokal = L[~L['klasse'].isin(['motorway', 'motorway_link', 'trunk_link'])]
ok = np.zeros(len(K), bool); ok[lokal['von']] = True; ok[lokal['nach']] = True; ok &= ~K['rand'].to_numpy()
idx_ok = np.flatnonzero(ok); baum = cKDTree(np.column_stack([kx[idx_ok], ky[idx_ok]]))
A = Anbindung(K, L, kx, ky, _vt['anbindung'], rng)
Z = umland.zonen(P, U['radius_km'], U['zone_km'])
zgew = Z['ew'].to_numpy(float) * np.where(Z['land'].to_numpy() == P.cfg.get('land'), 1.0, U['grenze_faktor'])

b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['lon', 'lat', 'typ', 'gemeinde', 'arbeitsplaetze'])
bx, by = (np.asarray(a) for a in zu3035.transform(b['lon'].to_numpy(), b['lat'].to_numpy()))
b_knoten = idx_ok[baum.query(np.column_stack([bx, by]))[1]]
unterkunft = np.flatnonzero(b['typ'].isin(T['unterkuenfte']).to_numpy() & (b['gemeinde'] == P.cfg['kernstadt']).to_numpy())
ziele = np.flatnonzero(b['typ'].isin(ZIELE['F'] + ZIELE['E']).to_numpy())
ziel_w = b['arbeitsplaetze'].to_numpy(float)[ziele] * np.where(b['typ'].iloc[ziele].isin(T['attraktionen']).to_numpy(), T['attraktion_gewicht'], 1.0)


def stunden(verteilung, n):
    g = np.array(verteilung, float); g /= g.sum()
    return (rng.choice(24, n, p=g) * 3600 + rng.integers(0, 3600, n)).astype(np.int64)


def ziel_ab(x, y, n):
    """n Ziele im Gebiet ab (x, y): Gewicht · exp(-beta · km)."""
    w = ziel_w * np.exp(-T['beta_km'] * np.hypot(bx[ziele] - x, by[ziele] - y) / 1000)
    return ziele[rng.choice(len(ziele), n, p=w / w.sum())]


def zonen_ab(x, y, n, beta):
    if not len(Z): return np.full(n, x), np.full(n, y)
    w = zgew * np.exp(-beta * np.hypot(Z['x'].to_numpy() - x, Z['y'].to_numpy() - y) / 1000)
    z = rng.choice(len(Z), n, p=w / w.sum())
    return Z['x'].to_numpy()[z], Z['y'].to_numpy()[z]


zeilen = []


def fahrt(von, nach, t):
    zeilen.append(pd.DataFrame({'von': np.asarray(von, np.int64), 'nach': np.asarray(nach, np.int64), 'abfahrt_s': np.asarray(t, np.int64)}))


gaeste = TZ['naechtigungen'] / 365
ankuenfte = TZ['ankuenfte'] / 365
pro = {'gaeste_je_nacht': round(gaeste), 'ankuenfte_je_tag': round(ankuenfte), 'unterkuenfte': int(len(unterkunft))}
if len(unterkunft):
    w_u = b['arbeitsplaetze'].to_numpy(float)[unterkunft]; w_u /= w_u.sum()
    # An- und Abreise mit dem Pkw (Fahrzeuge = Personen · Anteil / Personen je Pkw)
    n_an = rng.poisson(ankuenfte * T['anreise_pkw_anteil'] / T['personen_je_pkw'])
    u = unterkunft[rng.choice(len(unterkunft), n_an, p=w_u)]
    qx, qy = zonen_ab(bx[u].mean(), by[u].mean(), n_an, T['beta_herkunft_km'])
    fahrt(A.einfahrt(b_knoten[u], qx, qy), b_knoten[u], stunden(T['ankunft_stunden'], n_an))
    u = unterkunft[rng.choice(len(unterkunft), n_an, p=w_u)]
    qx, qy = zonen_ab(bx[u].mean(), by[u].mean(), n_an, T['beta_herkunft_km'])
    fahrt(b_knoten[u], A.ausfahrt(b_knoten[u], qx, qy), stunden(T['abreise_stunden'], n_an))
    # Ausflüge mit dem Pkw: Unterkunft -> Ziel -> Unterkunft
    n_aus = rng.poisson(gaeste * T['pkw_ausfluege_je_gast'] / T['personen_je_pkw'])
    u = unterkunft[rng.choice(len(unterkunft), n_aus, p=w_u)]
    hin = stunden(T['ausflug_stunden'], n_aus); dauer = (rng.exponential(T['ausflug_dauer_h'], n_aus) * 3600).astype(np.int64)
    umland_ = rng.random(n_aus) < T['ausflug_umland_anteil']
    for i in np.flatnonzero(~umland_):
        j = ziel_ab(bx[u[i]], by[u[i]], 1)[0]
        fahrt([b_knoten[u[i]]], [b_knoten[j]], [hin[i]]); fahrt([b_knoten[j]], [b_knoten[u[i]]], [hin[i] + dauer[i]])
    iu = np.flatnonzero(umland_)
    if len(iu):
        qx, qy = zonen_ab(bx[u[iu]].mean(), by[u[iu]].mean(), len(iu), T['beta_ausflug_km'])
        fahrt(b_knoten[u[iu]], A.ausfahrt(b_knoten[u[iu]], qx, qy), hin[iu])
        fahrt(A.einfahrt(b_knoten[u[iu]], qx, qy), b_knoten[u[iu]], hin[iu] + dauer[iu])
    pro.update(anreise_pkw=int(n_an), ausfluege_pkw=int(n_aus))
# Tagesgäste aus dem Umland und von weiter her (über die Ränder)
n_tag = rng.poisson(ankuenfte * T['tagesgaeste_je_ankunft'] * T['tagesgast_pkw_anteil'] / T['personen_je_pkw'])
if n_tag and len(ziele):
    cx, cy = bx[ziele].mean(), by[ziele].mean()
    qx, qy = zonen_ab(cx, cy, n_tag, T['beta_herkunft_km'])
    w = ziel_w / ziel_w.sum(); j = ziele[rng.choice(len(ziele), n_tag, p=w)]
    an = stunden(T['ausflug_stunden'], n_tag); dauer = (rng.exponential(T['tagesgast_dauer_h'], n_tag) * 3600).astype(np.int64)
    fahrt(A.einfahrt(b_knoten[j], qx, qy), b_knoten[j], an)
    fahrt(b_knoten[j], A.ausfahrt(b_knoten[j], qx, qy), an + dauer)
    pro['tagesgaeste_pkw'] = int(n_tag)

f = pd.concat(zeilen, ignore_index=True) if zeilen else leer[['von', 'nach', 'abfahrt_s']]
f = f[f['von'] != f['nach']].reset_index(drop=True)
f['abfahrt_s'] = f['abfahrt_s'].clip(0, 26 * 3600).astype(np.int32)
f.insert(0, 'person', np.int64(-4)); f['art'] = 'tourist'
f.to_parquet(P.daten('kfz_touristen.parquet'), index=False)
pro.update(fahrten=int(len(f)), jahr=TZ['jahr'], quelle=TZ['quelle'], stufe='A (Mengen) / S (Verhalten)')
json.dump(pro, open(P.daten('touristen_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"Touristen: {pro['gaeste_je_nacht']} Gäste je Nacht in {pro['unterkuenfte']} Unterkünften, {pro['ankuenfte_je_tag']} Ankünfte je Tag | "
      f"{len(f)} Pkw-Fahrten (Anreise {pro.get('anreise_pkw', 0)}, Ausflüge {pro.get('ausfluege_pkw', 0)}, Tagesgäste {pro.get('tagesgaeste_pkw', 0)})")
