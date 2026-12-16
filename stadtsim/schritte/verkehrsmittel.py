"""Verkehrsmittelwahl je Tour und Wege der Tagespläne.

Aufruf: python -m stadtsim.schritte.verkehrsmittel <stadt>
    -> daten/wege.parquet               person, nr (Ziel-Glied), zweck, modus, abfahrt_min, dauer_min, von/nach (lon, lat,
                                         zelle), aussen (Weg über die Gebietsgrenze)
    -> daten/haushalte_pkw.parquet      id (Haushalt), pkw
    -> daten/verkehrsmittel_pruefung.json

1. Pkw je Haushalt (0, 1, 2) nach Kernstadt/Umland und Zahl der Erwachsenen; Führerschein je Erwachsenem.
2. Je Tour (Wohnung -> … -> Wohnung) ein Verkehrsmittel: multinomiales Logit über Fuß, Rad, Auto (nur mit Pkw und
   Führerschein), Mitfahrer (Pkw im Haushalt) und Öffis; Nutzen = ASC + beta · Summe der Wegzeiten aus den R5-Matrizen
   (Auto mit Parkzuschlag). Wege über die Gebietsgrenze nach festen Anteilen.
"""
import json, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from pyproj import Transformer
from stadtsim.profil import aus_argv

P = aus_argv()
V = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'mobilitaet.toml', 'rb'))['verkehrsmittel']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'verkehrsmittel')])
MODI = ['fuss', 'rad', 'auto', 'mitfahrer', 'oev']
pl = pd.read_parquet(P.daten('plaene.parquet'))
pe = pd.read_parquet(P.daten('personen.parquet'), columns=['id', 'haushalt', 'alter'])
hh = pd.read_parquet(P.daten('haushalte.parquet'), columns=['id', 'gemeinde', 'typ'])
rz = np.load(P.daten('reisezeiten.npz'))
zellen = rz['zellen']; R = float(rz['raster_m'])
mat = {m: rz[m] for m in ('fuss', 'rad', 'auto', 'oev') if m in rz.files}
kern = P['kernstadt']

# --- 1. Pkw und Führerschein -----------------------------------------------------------------------------------
erw = pe[pe['alter'] >= 18].groupby('haushalt').size()
hh['erwachsene'] = hh['id'].map(erw).fillna(0).astype(int)
ist_kern = (hh['gemeinde'] == kern).to_numpy()
p1 = np.where(ist_kern, V['pkw_haushalt_kern'], V['pkw_haushalt_umland'])
p2 = np.where(ist_kern, V['zweit_pkw_kern'], V['zweit_pkw_umland'])
pkw = (rng.random(len(hh)) < p1).astype(int)
pkw += ((pkw == 1) & (hh['erwachsene'].to_numpy() >= 2) & (rng.random(len(hh)) < p2)).astype(int)
pkw[(hh['typ'] == 'anstalt').to_numpy() | (hh['erwachsene'].to_numpy() == 0)] = 0
hh['pkw'] = pkw
hh[['id', 'pkw']].to_parquet(P.daten('haushalte_pkw.parquet'), index=False)
alter = pe['alter'].to_numpy()
fs = (alter >= 18) & (rng.random(len(pe)) < np.where(alter >= 80, V['fuehrerschein'] / 2, V['fuehrerschein']))
pe['fs'] = fs
pe = pe.merge(hh[['id', 'pkw', 'erwachsene']].rename(columns={'id': 'haushalt'}), on='haushalt', how='left')
fahrer_hh = pe[pe['fs']].groupby('haushalt').size()
pe['auto_verf'] = pe['fs'] & (rng.random(len(pe)) < np.minimum(1, pe['pkw'] / pe['haushalt'].map(fahrer_hh).fillna(1).clip(lower=1)))
info = pe.set_index('id')

# --- 2. Wege der Pläne -------------------------------------------------------------------------------------------
pl = pl.sort_values(['person', 'nr']).reset_index(drop=True)
proj = Transformer.from_crs(4326, P.proj.epsg or 3035, always_xy=True)
x, y = proj.transform(pl['lon'].fillna(0).to_numpy(), pl['lat'].fillna(0).to_numpy())
ix, iy = np.floor(np.asarray(x) / R).astype(np.int64), np.floor(np.asarray(y) / R).astype(np.int64)
zidx = {(int(a), int(b)): i for i, (a, b) in enumerate(zellen[:, 5:7].astype(np.int64))}
pl['zelle'] = [zidx.get((a, b), -1) if not np.isnan(lo) else -1 for a, b, lo in zip(ix, iy, pl['lon'])]
nachher = pl.iloc[1:].reset_index(drop=True); vorher = pl.iloc[:-1].reset_index(drop=True)
gleich = (nachher['person'].to_numpy() == vorher['person'].to_numpy())
w = pd.DataFrame({'person': nachher['person'][gleich].to_numpy(), 'nr': nachher['nr'][gleich].to_numpy(), 'zweck': nachher['aktivitaet'][gleich].to_numpy(),
                  'abfahrt_min': vorher['ende_min'][gleich].to_numpy(), 'von_zelle': vorher['zelle'][gleich].to_numpy(), 'nach_zelle': nachher['zelle'][gleich].to_numpy(),
                  'von_lon': vorher['lon'][gleich].to_numpy(), 'von_lat': vorher['lat'][gleich].to_numpy(),
                  'nach_lon': nachher['lon'][gleich].to_numpy(), 'nach_lat': nachher['lat'][gleich].to_numpy()})
w['aussen'] = (w['von_zelle'] < 0) | (w['nach_zelle'] < 0)
# Tour-Nummer: eine Tour endet mit der Rückkehr nach Hause (zweck H)
w['tour'] = w.groupby('person')['zweck'].transform(lambda s: (s.shift(1, fill_value='') == 'H').cumsum())


def zeit(m, a, b):
    """Wegzeit in Minuten aus der Matrix; innerhalb einer Zelle feste Werte; nicht erreichbar = inf."""
    if m == 'mitfahrer': m = 'auto'
    if m not in mat: return np.full(len(a), np.inf)
    t = mat[m][a, b].astype(float)
    t[t >= 65535] = np.inf
    gleich = a == b
    t[gleich] = V['binnen_min'][m]
    return t


innen = ~w['aussen'].to_numpy()
a = w['von_zelle'].to_numpy().clip(0); b = w['nach_zelle'].to_numpy().clip(0)
t = {m: np.where(innen, zeit(m, a, b), np.nan) for m in MODI}
# Parkzuschlag nach Lage des Ziels (Kernstadt: Zellen, deren Schwerpunkt in der Kernstadt liegt -> über die Gemeinde
# der Wohnung genähert: Wege mit Ziel in dichten Zellen bekommen den Kernzuschlag)
dichte = zellen[:, 4]
kern_zelle = dichte >= np.quantile(dichte, 0.75)
park_min = np.where(kern_zelle[b], V['parken_min_kern'], V['parken_min_umland'])
t['auto'] = t['auto'] + park_min; t['mitfahrer'] = t['mitfahrer'] + park_min / 2
# R5 liefert für "Öffis + Gehen" auch den reinen Fußweg, wenn er schneller ist: Öffis gelten nur, wenn sie spürbar
# schneller sind als Gehen (sonst fährt niemand)
t['oev'] = np.where(t['oev'] < t['fuss'] - V['oev_vorteil_min'], t['oev'], np.inf)
for m, mx in V['max_min'].items(): t[m] = np.where(t[m] > mx, np.inf, t[m])
# Tour-Summen und Verfügbarkeit je Person
w_t = w[innen].assign(**{f't_{m}': t[m][innen] for m in MODI})
tour = w_t.groupby(['person', 'tour'])[[f't_{m}' for m in MODI]].sum(min_count=1)
pid = tour.index.get_level_values('person').to_numpy()
al = info['alter'].reindex(pid).fillna(40).to_numpy()
verf = {'fuss': np.ones(len(tour), bool), 'rad': al >= V['rad_ab_alter'],
        'auto': info['auto_verf'].reindex(pid).fillna(False).to_numpy(bool),
        'mitfahrer': (info['pkw'].reindex(pid).fillna(0).to_numpy() > 0) & ~info['auto_verf'].reindex(pid).fillna(False).to_numpy(bool),
        'oev': np.ones(len(tour), bool)}
zeiten_t = np.column_stack([tour[f't_{m}'].to_numpy() for m in MODI])
moeglich = np.column_stack([verf[m] for m in MODI]) & np.isfinite(zeiten_t)
moeglich[~moeglich.any(1), 0] = True   # niemand ohne Möglichkeit: zu Fuß (auch über 60 min)
zeiten_t = np.where(np.isfinite(zeiten_t), zeiten_t, 1e4)
gumbel = rng.gumbel(size=zeiten_t.shape)
anz_wege = w_t.groupby(['person', 'tour']).size().reindex(tour.index).to_numpy()
asc = np.array([V['asc'][m] for m in MODI], float); beta = np.array([V['beta_min'][m] for m in MODI], float)


def waehlen(asc):
    u = np.where(moeglich, asc[None, :] + beta[None, :] * zeiten_t, -np.inf) + gumbel
    return np.argmax(u, axis=1)


land = P.cfg.get('land', 'AT')
ziel = V.get('ziel_split', {}).get(land)
kalib = []
if V.get('kalibrieren') and ziel:
    z_ = np.array([ziel[m] for m in MODI]); z_ /= z_.sum()
    for it in range(25):   # ASC nach der Methode von Train: asc += ln(Ziel / Ist), Anteile nach Wegen gezählt
        wahl = waehlen(asc)
        ist = np.bincount(wahl, weights=anz_wege, minlength=len(MODI)) / anz_wege.sum()
        kalib.append(float(np.abs(ist - z_).sum() / 2))
        if kalib[-1] < 0.002: break
        asc += np.log(np.maximum(z_, 1e-6) / np.maximum(ist, 1e-6))
        asc -= asc[0]
wahl = waehlen(asc)
tour['modus'] = np.array(MODI)[wahl]
w = w.merge(tour[['modus']].reset_index(), on=['person', 'tour'], how='left')
# Wege über die Gebietsgrenze
au = w['aussen'].to_numpy()
am = list(V['aussen']); ap = np.array([V['aussen'][k] for k in am]); ap /= ap.sum()
w.loc[au, 'modus'] = np.array(am)[rng.choice(len(am), au.sum(), p=ap)]
# Wegdauer
dauer = np.full(len(w), np.nan)
for m in MODI:
    sel = (w['modus'] == m).to_numpy() & ~au
    dauer[sel] = zeit(m, w['von_zelle'].to_numpy()[sel].clip(0), w['nach_zelle'].to_numpy()[sel].clip(0))
dauer[au] = 30
w['dauer_min'] = np.where(np.isfinite(dauer), np.round(dauer), 60).astype('int16')
w = w.drop(columns=['tour'])
w.to_parquet(P.daten('wege.parquet'), compression='zstd', index=False)

# --- Prüfung -----------------------------------------------------------------------------------------------------
ew = w[w['person'] <= pe['id'].max()]
split = ew['modus'].value_counts(normalize=True)
pr = {'wege': int(len(w)), 'wege_einwohner': int(len(ew)), 'modal_split': {k: round(float(v), 3) for k, v in split.items()},
      'modal_split_kernstadt': {}, 'pkw_je_1000': round(1000 * hh['pkw'].sum() / max(len(pe), 1)),
      'haushalte_mit_pkw': round(float((hh['pkw'] > 0).mean()), 3), 'asc': {m: round(float(a_), 3) for m, a_ in zip(MODI, asc)},
      'ziel_split': ziel, 'kalibrierung_abweichung': kalib[-1] if kalib else None, 'kalibrierung_runden': len(kalib), 'dauer_median_min': {m: float(ew.loc[ew['modus'] == m, 'dauer_min'].median()) for m in split.index}}
wg = pe.set_index('id')['haushalt'].map(hh.set_index('id')['gemeinde'])
k = ew[ew['person'].map(wg) == kern]
if len(k): pr['modal_split_kernstadt'] = {m: round(float(v), 3) for m, v in k['modus'].value_counts(normalize=True).items()}
json.dump(pr, open(P.daten('verkehrsmittel_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"{pr['wege']} Wege | Pkw je 1000 EW {pr['pkw_je_1000']}, Haushalte mit Pkw {pr['haushalte_mit_pkw']:.0%} | Modal Split "
      + ', '.join(f'{m} {100 * v:.0f}%' for m, v in pr['modal_split'].items()) + ' | Kernstadt: '
      + ', '.join(f'{m} {100 * v:.0f}%' for m, v in pr['modal_split_kernstadt'].items()))
