"""Regionalverkehr: Einkaufs-, Erledigungs-, Freizeit- und Besuchsfahrten der Bewohner des Umlands ins Gebiet.

Aufruf: python -m stadtsim.schritte.umland_nachfrage <stadt>   ->  daten/kfz_umland.parquet (wie kfz_fahrten, art umland)
                                                                       daten/umland_pruefung.json

Berufspendler kommen schon aus der Jobvergabe (Einpendler). Hier fehlt der übrige Verkehr der Umlandbewohner, für den die
Kernstadt ein Zentrum ist. Verfahren (Gravitationsmodell, Stufe L):
1. Umland: Bevölkerung im 100-m-Raster (AT: Statistik Austria; DE: Zensus 2022) im Umkreis [umland].radius_km um die
   Kernstadt, außerhalb des Untersuchungsgebiets, zusammengefasst zu Zonen von [umland].zone_km (Modul stadtsim.umland).
   Zonen jenseits der Staatsgrenze: Anziehung des Gebiets mal [umland].grenze_faktor (Grenzeffekt).
2. Wege je Einwohner und Zweck wie bei den Bewohnern des Gebiets (aus den Tagesplänen gemessen, nicht angenommen).
3. Zielwahl je Zone zwischen den Betrieben des Gebiets (Anziehung = Arbeitsplätze der Zielarten, gesammelt je
   Verkehrszelle) und dem Angebot im eigenen Umland (Anziehung = Einwohner der Umlandzonen × Angebot je Einwohner im
   Gebiet): exp(-beta · km) mit den regionalen Werten aus [umland].beta_km.
4. Anteil mit dem Auto als Lenker [umland].pkw_anteil; Ein- und Ausfahrt über die Randknoten nach Kapazität und Nähe zur
   Zone; Abfahrtszeiten und Aufenthaltsdauern wie bei den Gebietsbewohnern desselben Zwecks.
"""
import json, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from stadtsim import umland
from stadtsim.umland import zu3035
from stadtsim.profil import aus_argv

P = aus_argv()
_d = Path(__file__).resolve().parent.parent / 'vorgaben'
U = tomllib.load(open(_d / 'verkehr.toml', 'rb'))['umland']; ZIELE = tomllib.load(open(_d / 'mobilitaet.toml', 'rb'))['ziele']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'umland')])

# --- 1. Umlandbevölkerung -----------------------------------------------------------------------------------------
zonen = umland.zonen(P, U['radius_km'], U['zone_km'])
# Grenzeffekt: Wege über eine Staatsgrenze sind deutlich seltener als gleich weite im Inland ([umland].grenze_faktor)
grenze = np.where(zonen['land'].to_numpy() == P.cfg.get('land'), 1.0, U['grenze_faktor'])

# --- 2. Wege je Einwohner und Zweck (aus den Tagesplänen der Gebietsbewohner) --------------------------------------
pl = pd.read_parquet(P.daten('plaene.parquet'), columns=['person', 'nr', 'aktivitaet', 'beginn_min', 'ende_min'])
pe = pd.read_parquet(P.daten('personen.parquet'), columns=['id'])
pl = pl[pl['person'].isin(pe['id'])]
raten = (pl[pl['nr'] > 0]['aktivitaet'].value_counts() / len(pe)).to_dict()
ZWECKE = [z for z in ('E', 'R', 'F', 'V') if raten.get(z, 0) > 0]

# --- 3. Zielwahl --------------------------------------------------------------------------------------------------
b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['id', 'lon', 'lat', 'typ', 'arbeitsplaetze'])
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'einwohner'])
g = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat']).merge(gw, on='id')
ew_gebiet = len(pe)
zx, zy = zonen['x'].to_numpy(), zonen['y'].to_numpy()
K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
kap = np.zeros(len(K)); np.maximum.at(kap, L['von'].to_numpy(), L['kap_h'].to_numpy()); np.maximum.at(kap, L['nach'].to_numpy(), L['kap_h'].to_numpy())
kx, ky = zu3035.transform(K['lon'].to_numpy(), K['lat'].to_numpy())
ein_k = np.flatnonzero(K['einfahrt'].to_numpy()); aus_k = np.flatnonzero(K['ausfahrt'].to_numpy())
# Anschlussknoten im Gebiet (wie kfz_nachfrage)
from scipy.spatial import cKDTree
lokal = L[~L['klasse'].isin(['motorway', 'motorway_link', 'trunk_link'])]
ok = np.zeros(len(K), bool); ok[lokal['von']] = True; ok[lokal['nach']] = True; ok &= ~K['rand'].to_numpy()
idx_ok = np.flatnonzero(ok); baum = cKDTree(np.column_stack([np.asarray(kx)[idx_ok], np.asarray(ky)[idx_ok]]))


def rand_wahl(kand, x, y):
    d = np.hypot(x[:, None] - np.asarray(kx)[kand][None, :], y[:, None] - np.asarray(ky)[kand][None, :]) / 1000
    u = np.log(kap[kand])[None, :] - U['rand_beta_km'] * d + rng.gumbel(size=d.shape)
    return kand[np.argmax(u, axis=1)]


zeilen, pruef = [], {}
for zweck in ZWECKE:
    if zweck == 'V':
        ziel = g[g['einwohner'] > 0]; anz = ziel['einwohner'].to_numpy(float)
    else:
        ziel = b[b['typ'].isin(ZIELE[zweck])]; anz = ziel['arbeitsplaetze'].to_numpy(float)
    tx, ty = zu3035.transform(ziel['lon'].to_numpy(), ziel['lat'].to_numpy())
    beta = U['beta_km'][zweck]
    # Anteil der Wege einer Zone, die ins Gebiet gehen: Gebiet gegen eigenes Umland (Angebot je Einwohner wie im Gebiet)
    je_ew = anz.sum() / ew_gebiet
    d_geb = np.hypot(zx[:, None] - np.asarray(tx)[None, :], zy[:, None] - np.asarray(ty)[None, :]) / 1000
    a_geb = (anz[None, :] * np.exp(-beta * d_geb)).sum(1)
    d_uml = np.hypot(zx[:, None] - zx[None, :], zy[:, None] - zy[None, :]) / 1000
    np.fill_diagonal(d_uml, U['zone_km'] / 2)
    a_uml = (zonen['ew'].to_numpy()[None, :] * je_ew * np.exp(-beta * d_uml)).sum(1)
    anteil = grenze * a_geb / (grenze * a_geb + a_uml)
    wege = zonen['ew'].to_numpy() * raten[zweck] * anteil * U['pkw_anteil']
    n_z = rng.poisson(wege)
    pruef[zweck] = {'wege_ins_gebiet_pkw': int(n_z.sum()), 'anteil_ins_gebiet_mittel': round(float(np.average(anteil, weights=zonen['ew'])), 3)}
    # Zeiten wie die Gebietsbewohner (Beginn und Dauer der Aktivität dieses Zwecks)
    akt = pl[(pl['aktivitaet'] == zweck) & (pl['ende_min'] > 0)]
    for zi in np.flatnonzero(n_z):
        k = n_z[zi]
        # Ziel: Betrieb im Gebiet ∝ Anziehung · exp(-beta d)
        w = anz * np.exp(-beta * d_geb[zi]); w /= w.sum()
        j = rng.choice(len(ziel), k, p=w)
        stichprobe = akt.sample(k, replace=True, random_state=int(rng.integers(1 << 31)))
        beginn = stichprobe['beginn_min'].to_numpy() * 60 + rng.integers(0, 60, k)
        ende = stichprobe['ende_min'].to_numpy() * 60 + rng.integers(0, 60, k)
        ziel_k = idx_ok[baum.query(np.column_stack([np.asarray(tx)[j], np.asarray(ty)[j]]))[1]]
        x0 = np.full(k, zx[zi]); y0 = np.full(k, zy[zi])
        rein = rand_wahl(ein_k, x0, y0); raus = rand_wahl(aus_k, x0, y0)
        weg = np.hypot(np.asarray(kx)[rein] - np.asarray(tx)[j], np.asarray(ky)[rein] - np.asarray(ty)[j]) / 1000 / 40 * 3600
        zeilen.append(pd.DataFrame({'person': -2, 'von': rein, 'nach': ziel_k, 'abfahrt_s': np.maximum(0, beginn - weg).astype(np.int32), 'art': 'umland'}))
        zeilen.append(pd.DataFrame({'person': -2, 'von': ziel_k, 'nach': raus, 'abfahrt_s': np.maximum(beginn, ende).astype(np.int32), 'art': 'umland'}))
f = pd.concat(zeilen, ignore_index=True) if zeilen else pd.DataFrame(columns=['person', 'von', 'nach', 'abfahrt_s', 'art'])
f = f[f['von'] != f['nach']].astype({'person': 'int64', 'von': 'int64', 'nach': 'int64', 'abfahrt_s': 'int32'}).reset_index(drop=True)
f.to_parquet(P.daten('kfz_umland.parquet'), index=False)
pr = {'umland_einwohner': int(zonen['ew'].sum()), 'zonen': int(len(zonen)), 'radius_km': U['radius_km'], 'fahrten': int(len(f)),
      'wege_je_einwohner_gebiet': {k: round(v, 3) for k, v in raten.items()}, 'zwecke': pruef, 'stufe': 'L'}
json.dump(pr, open(P.daten('umland_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"Umland: {pr['umland_einwohner']} Einwohner in {pr['zonen']} Zonen | {len(f)} Kfz-Fahrten ins und aus dem Gebiet | "
      + ', '.join(f"{z}: {v['wege_ins_gebiet_pkw']} ({100 * v['anteil_ins_gebiet_mittel']:.0f} % der Wege ins Gebiet)" for z, v in pruef.items()))
