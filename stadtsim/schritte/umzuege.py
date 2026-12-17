"""Umzüge (Phase F, Teil 2): Wohnungsmarkt über mehrere Jahre im Rechenkern, Prüfung gegen die Binnenwanderung.

Aufruf: python -m stadtsim.schritte.umzuege <stadt>
    -> daten/umzuege.parquet          je Umzug: jahr, haushalt, neu, von, nach (Wohnung, -1 = außerhalb), personen, art
                                      (0 innerhalb des Gebiets, 1 Wegzug und Zuzug)
    -> daten/wohnungen_ende.parquet   Wohnungen nach dem letzten Jahr: id, haushalt, besitz, miete_m2, marktmiete_m2, preis_m2, mietdauer
    -> daten/umzuege_pruefung.json    Jahresbilanz und Prüfung

Vorbereitung je Haushalt: Einkommen (Erwerbstätige aus dem Personalaufwand ihres Betriebs, sonst Pauschalen), Arbeitsort
(Betrieb des ersten Erwerbstätigen), Umzugswunsch je Jahr (Mieter aus der Mietvertragsdauer des Mikrozensus nach
Rechtsverhältnis, Bundesland und Alter; Eigentümer aus der Literatur). Den Markt rechnet stadtsim-wohnen (kern/).
Prüfung (AT): Umzüge in Personen je 1 000 Einwohner innerhalb der Gemeinden und zwischen den Gemeinden des Gebiets gegen die
Binnenwanderung 2020–2024 (Statistik Austria). Der Wegzug aus dem Gebiet ist angenommen (anteil_weg) und wird nur gezeigt.
"""
import json, subprocess, tomllib
from pathlib import Path
import numpy as np, pandas as pd
from stadtsim.profil import aus_argv, STAEDTE, WURZEL

P = aus_argv()
CODE = Path(__file__).resolve().parent.parent
V = tomllib.load(open(CODE / 'vorgaben' / 'wohnungsmarkt.toml', 'rb'))
U = V['umzuege']
AT = P.cfg.get('land') == 'AT'
NAT = STAEDTE / '_national' / 'AT'
TMP = P.daten('_umzuege'); TMP.mkdir(exist_ok=True)

w = pd.read_parquet(P.daten('wohnungen.parquet'))
gk = pd.read_parquet(P.daten('gebaeude_markt.parquet'), columns=['id', 'gemeinde', 'lage'])
g = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat'])
w = w.merge(g.rename(columns={'id': 'gebaeude'}), on='gebaeude', how='left').merge(gk.rename(columns={'id': 'gebaeude'}), on='gebaeude', how='left')
x, y = P.proj.xy(w['lon'].to_numpy(), w['lat'].to_numpy())
gemeinden = sorted(set(w['gemeinde'].fillna('')))
gem_idx = {n: i for i, n in enumerate(gemeinden)}
zx, zy = np.floor(np.asarray(x) / U['zone_m']).astype(np.int64), np.floor(np.asarray(y) / U['zone_m']).astype(np.int64)
zone = pd.factorize(zx * 100000 + zy)[0].astype(np.uint32)

# --- Haushalte: Einkommen, Arbeitsort, Umzugswunsch ---------------------------------------------------------------------------
hh = pd.read_parquet(P.daten('haushalte.parquet'), columns=['id', 'typ', 'groesse'])
hh = hh[hh['typ'] != 'anstalt'].set_index('id')
pe = pd.read_parquet(P.daten('personen.parquet'), columns=['id', 'haushalt', 'alter'])
pa_ = pd.read_parquet(P.daten('personen_arbeit.parquet'), columns=['id', 'status', 'betrieb'])
pe = pe.merge(pa_, on='id', how='left')
b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['id', 'lon', 'lat', 'arbeitsplaetze'])
lohn = None
if P.daten('betriebe_bilanz.parquet').exists():
    bb = pd.read_parquet(P.daten('betriebe_bilanz.parquet'), columns=['id', 'personal']).merge(b[['id', 'arbeitsplaetze']], on='id')
    lohn = (bb['personal'] / bb['arbeitsplaetze'].clip(lower=1) / U['lohnnebenkosten'] * U['netto_anteil'] / 12).set_axis(bb['id'])
erw = pe['status'] == 'erwerbstaetig'
med = float(lohn.median()) if lohn is not None else 2300.0
ek = np.where(erw, (lohn.reindex(pe['betrieb']).to_numpy() if lohn is not None else med), np.where(pe['alter'] >= 65, U['pension_netto'],
              np.where(pe['alter'] >= 18, U['sonst_netto'], 0)))
pe['einkommen'] = np.nan_to_num(ek, nan=med)
einkommen = pe.groupby('haushalt')['einkommen'].sum()
kopf_alter = pe.groupby('haushalt')['alter'].max()
bx, by = P.proj.xy(b['lon'].to_numpy(), b['lat'].to_numpy())
bpos = pd.DataFrame({'ax': bx, 'ay': by}, index=b['id'])
arbeit = pe[erw & (pe['betrieb'] >= 0)].groupby('haushalt')['betrieb'].first()
ax = bpos['ax'].reindex(arbeit.to_numpy()).set_axis(arbeit.index); ay = bpos['ay'].reindex(arbeit.to_numpy()).set_axis(arbeit.index)

# Mietdauer -> Umzugswunsch je Jahr
md = pd.read_parquet(NAT / 'mietdauer.parquet').set_index('merkmal')['median_jahre']
bl = {'5': 'Salzburg', '7': 'Tirol'}.get(str(P.cfg.get('region', '')).split('-')[-1], 'Tirol')
f_bl = md[bl] / md['Insgesamt'] if AT else 1.0
f_alter = lambda a: np.where(a < 30, md['bis unter 30 Jahre'], np.where(a < 60, md['30 bis unter 60 Jahre'], md['60 und mehr Jahre'])) / md['Einpersonenhaushalte']
median_rv = {'miete': md['andere Hauptmiete'], 'gemeinde': md['Gemeindewohnung'], 'genossenschaft': md['Genossenschaftswohnung']}
bew = w[w['haushalt'] >= 0].set_index('haushalt')
rv = bew['rechtsverhaeltnis']
alter_h = kopf_alter.reindex(rv.index).fillna(40).to_numpy()
median_h = rv.map(median_rv).to_numpy(float) * f_bl * f_alter(alter_h)
rate = np.where(rv.isin(list(median_rv)), 1 - 2.0 ** (-1 / np.maximum(median_h, 0.5)),
                np.where(rv.str.contains('eigentum'), U['rate_eigentum'], U['rate_sonstige']))
besitz = rv.map({'miete': 0, 'gemeinde': 1, 'genossenschaft': 1, 'hauseigentum': 2, 'wohnungseigentum': 2, 'sonstige': 3}).fillna(0).astype(np.uint8)
H = pd.DataFrame({'id': rv.index.to_numpy().astype(np.int64), 'personen': hh['groesse'].reindex(rv.index).fillna(1).clip(1, 255).astype(np.uint8).to_numpy(),
                  'rate': rate.astype(np.float32), 'arbeit_x': ax.reindex(rv.index).to_numpy(np.float32), 'arbeit_y': ay.reindex(rv.index).to_numpy(np.float32),
                  'einkommen': einkommen.reindex(rv.index).fillna(med).to_numpy(np.float32), 'besitz': besitz.to_numpy()})
H.to_parquet(TMP / 'haushalte.parquet', index=False)
WE = pd.DataFrame({'id': w['id'].astype(np.int64), 'x': np.asarray(x, np.float32), 'y': np.asarray(y, np.float32), 'zone': zone,
                   'gemeinde': w['gemeinde'].fillna('').map(gem_idx).astype(np.uint16), 'flaeche': w['flaeche_m2'].astype(np.float32),
                   'haushalt': w['haushalt'].astype(np.int64), 'sozial': w['rechtsverhaeltnis'].isin(['gemeinde', 'genossenschaft']).astype(np.uint8),
                   'miete_m2': w['miete_m2'].astype(np.float32), 'marktmiete_m2': w['marktmiete_m2'].astype(np.float32),
                   'preis_m2': w['preis_m2'].fillna(w['preis_m2'].median()).astype(np.float32), 'lage': w['lage'].fillna(1).astype(np.float32),
                   'mietdauer': w['mietdauer'].astype(np.float32)})
# Sozialwohnungen bleiben sozial, auch wenn sie leer stehen: Häuser der Gemeinde und Genossenschaften
soz_geb = set(w.loc[w['rechtsverhaeltnis'].isin(['gemeinde', 'genossenschaft']), 'gebaeude'])
WE['sozial'] = w['gebaeude'].isin(soz_geb).astype(np.uint8)
WE.to_parquet(TMP / 'wohnungen.parquet', index=False)
ein = {k: U[k] for k in ('jahre', 'kandidaten', 'b_platz', 'b_kosten', 'b_ueber_budget', 'b_lage', 'b_arbeit_km', 'b_distanz_km', 'b_gemeinde', 'b_bleiben', 'anteil_weg',
                         'budget_anteil', 'annuitaet_monat', 'm2_basis', 'm2_je_person', 'sozial_einkommen_max', 'mietanpassung', 'mietanpassung_max')}
ein['seed'] = V['seed']
json.dump(ein, open(TMP / 'einstellungen.json', 'w'))

# --- Rechenkern ----------------------------------------------------------------------------------------------------------------
binr = WURZEL / 'kern' / 'target' / 'release' / 'stadtsim-wohnen'
subprocess.run(['cargo', 'build', '--release', '-q', '--bin', 'stadtsim-wohnen'], cwd=WURZEL / 'kern', check=True)
r = subprocess.run([str(binr), str(TMP / 'wohnungen.parquet'), str(TMP / 'haushalte.parquet'), str(TMP / 'einstellungen.json'),
                    str(P.daten('umzuege.parquet')), str(P.daten('wohnungen_ende.parquet'))], check=True, capture_output=True, text=True)
erg = json.loads(r.stdout)
for f in TMP.iterdir(): f.unlink()
TMP.rmdir()

# --- Prüfung -------------------------------------------------------------------------------------------------------------------
jahre = erg['jahre']
pers = int(H['personen'].astype(int).sum())
u = pd.read_parquet(P.daten('umzuege.parquet'))
innen = u[u['art'] == 0]
gw = WE.set_index('id')['gemeinde']
gleich = gw.reindex(innen['von']).to_numpy() == gw.reindex(innen['nach']).to_numpy()
n_j = len(jahre)
sim = {'innerhalb_gemeinde': int(innen.loc[gleich, 'personen'].astype(int).sum()) / n_j,
       'zwischen_gemeinden_im_gebiet': int(innen.loc[~gleich, 'personen'].astype(int).sum()) / n_j,
       'weg_aus_dem_gebiet': int(u.loc[(u['art'] == 1) & (u['nach'] == -1), 'personen'].astype(int).sum()) / n_j}
pr = {'jahre': jahre, 'personen_im_modell': pers, 'gemeinden': len(gemeinden),
      'simuliert_personen_je_jahr': {k: round(v) for k, v in sim.items()},
      'simuliert_je_1000': {k: round(1000 * v / pers, 1) for k, v in sim.items()},
      'umzugswunsch_mittel': round(float(H['rate'].mean()), 3)}
pos = WE.set_index('id')[['x', 'y']]
d_km = np.hypot(*(pos.reindex(innen['nach']).to_numpy() - pos.reindex(innen['von']).to_numpy()).T) / 1000
if len(d_km): pr['umzugsweite_km'] = {'median': round(float(np.median(d_km)), 1), 'p90': round(float(np.percentile(d_km, 90)), 1)}
stat = P.json('daten', 'gemeinden_statistik.json') if P.daten('gemeinden_statistik.json').exists() else {}
gkz = {n: str(v.get('gkz') or '') for n, v in stat.items()}
if AT and (NAT / 'binnenwanderung.parquet').exists():
    bw = pd.read_parquet(NAT / 'binnenwanderung.parquet')
    region = {gkz[n] for n in gemeinden if len(gkz.get(n, '')) == 5}
    bev = sum(v.get('bev') or 0 for n, v in stat.items() if gkz.get(n) in region)
    t = bw[bw['von'].isin(region) | bw['nach'].isin(region)]
    nj = t['jahr'].nunique()
    amt = {'innerhalb_gemeinde': t.loc[(t['von'] == t['nach']) & t['von'].isin(region), 'n'].sum() / nj,
           'zwischen_gemeinden_im_gebiet': t.loc[(t['von'] != t['nach']) & t['von'].isin(region) & t['nach'].isin(region), 'n'].sum() / nj,
           'weg_aus_dem_gebiet': t.loc[t['von'].isin(region) & ~t['nach'].isin(region), 'n'].sum() / nj}
    pr['amtlich'] = {'quelle': 'Statistik Austria, Wanderungen innerhalb Österreichs ' + f"{bw['jahr'].min()}–{bw['jahr'].max()} (Mittel je Jahr)",
                     'einwohner': bev, 'personen_je_jahr': {k: round(v) for k, v in amt.items()},
                     'je_1000': {k: round(1000 * v / bev, 1) for k, v in amt.items()}}
    pr['verhaeltnis_je_1000'] = {k: round(pr['simuliert_je_1000'][k] / pr['amtlich']['je_1000'][k], 2) for k in sim if pr['amtlich']['je_1000'][k] > 0}
json.dump(pr, open(P.daten('umzuege_pruefung.json'), 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in pr.items() if k != 'jahre'}, ensure_ascii=False))
for j in jahre: print(' ', j)
