"""Tagespläne: Aktivitätenkette je Person für einen Werktag, mit Orten und Zeiten.

Aufruf: python -m stadtsim.schritte.plaene <stadt>
    -> daten/plaene.parquet          person, nr, aktivitaet (H A B E R F V), ort (gebaeude, betrieb, aussen), ort_id,
                                      lon, lat, beginn_min, ende_min (-1 = bis Tagesende)
    -> daten/plaene_pruefung.json

Verfahren (aktivitätsbasiert, nach dem Muster von MATSim-Plänen; Parameter in stadtsim/vorgaben/mobilitaet.toml):
1. Kette nach Erwerbsstatus ziehen (wer das Haus nicht verlässt, hat nur H).
2. Ankerorte: Arbeit = Betrieb aus dem Schritt arbeit (außerhalb des Gebiets: Ort "aussen"); Ausbildung = Schule,
   Kindergarten bzw. Hochschule, gezogen nach Größe und Entfernung zur Wohnung.
3. Übrige Ziele (Einkauf, Erledigung, Freizeit, Besuch) nach einem Gravitationsmodell um den vorigen Ort:
   Anziehung ∝ Arbeitsplätze des Betriebs (Besuch: Einwohner des Wohngebäudes), Abfall exp(-beta · km).
4. Zeiten: Beginn und Dauer der Anker aus Verteilungen; Wege vorläufig mit Luftlinie / weg_kmh + 5 min.
5. Einpendler von außerhalb: je besetzbarem Arbeitsplatz ohne Person aus dem Gebiet eine Person "aussen-A-aussen".
"""
import json, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from pyproj import Transformer
from stadtsim.profil import aus_argv

P = aus_argv()
M = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'mobilitaet.toml', 'rb'))
Z = M['zeiten']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'plaene')])
proj = Transformer.from_crs(4326, P.proj.epsg or 3035, always_xy=True)
km = lambda lon, lat: [v / 1000 for v in proj.transform(np.asarray(lon, float), np.asarray(lat, float))]

p = pd.read_parquet(P.daten('personen.parquet'), columns=['id', 'gebaeude', 'alter', 'geschlecht'])
p = p.merge(pd.read_parquet(P.daten('personen_arbeit.parquet'), columns=['id', 'status', 'betrieb']), on='id')
g = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat']).set_index('id')
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'einwohner']).set_index('id')
b = pd.read_parquet(P.daten('betriebe.parquet'))
b = b.merge(pd.read_parquet(P.daten('betriebe_besetzung.parquet')), on='id', how='left')
b = b[b['arbeitsplaetze'] > 0].reset_index(drop=True)
b['x'], b['y'] = km(b['lon'], b['lat'])
p = p[p['gebaeude'] >= 0].reset_index(drop=True)
p['lon'] = g['lon'].reindex(p['gebaeude']).to_numpy(); p['lat'] = g['lat'].reindex(p['gebaeude']).to_numpy()
p['x'], p['y'] = km(p['lon'], p['lat'])
bpos = b.set_index('id')


def ziehen(von_x, von_y, kx, ky, gewicht, beta, block=1500):
    """Je Ausgangspunkt ein Ziel aus den Kandidaten: P ∝ gewicht · exp(-beta · d) (Gumbel-Max, blockweise)."""
    out = np.empty(len(von_x), dtype=np.int64)
    lw = np.log(np.maximum(gewicht, 1e-9))
    for i in range(0, len(von_x), block):
        d = np.hypot(von_x[i:i + block, None] - kx[None, :], von_y[i:i + block, None] - ky[None, :])
        u = lw[None, :] - beta * d + rng.gumbel(size=d.shape)
        out[i:i + block] = np.argmax(u, axis=1)
    return out


def kandidaten(typen):
    m = b['typ'].isin(typen).to_numpy()
    return np.flatnonzero(m)


def normal(mw, n, lo=0.0, hi=24.0):
    return np.clip(rng.normal(mw[0], mw[1], n), lo, hi)


# --- 1. Ketten -------------------------------------------------------------------------------------------------
kette = np.full(len(p), 'H', dtype=object)
for st, kt in M['ketten'].items():
    m = (p['status'] == st).to_numpy()
    if not m.any(): continue
    raus = rng.random(m.sum()) < M['aussen_haus'].get(st, 0.8)
    namen = list(kt); w = np.array([kt[k] for k in namen], float); w /= w.sum()
    gezogen = np.array(namen, dtype=object)[rng.choice(len(namen), m.sum(), p=w)]
    kette[np.flatnonzero(m)] = np.where(raus, gezogen, 'H')
# zusätzliche Tour am Nachmittag/Abend (Zweck nach [zusatztour.zweck])
zt = M['zusatztour']; zw = zt['zweck']; zk = list(zw); zp = np.array([zw[k] for k in zk], float); zp /= zp.sum()
q = p['status'].map({k: v for k, v in zt.items() if k != 'zweck'}).fillna(0).to_numpy()
extra = (kette != 'H') & (rng.random(len(p)) < q)
zusatz = np.array(zk, dtype=object)[rng.choice(len(zk), len(p), p=zp)]
kette = np.where(extra, kette + '-' + zusatz + '-H', kette)
p['kette'] = kette

# --- 2./3. Orte je Kettenglied --------------------------------------------------------------------------------
# Ausbildungsort je Person (falls die Kette B enthält)
ausb = np.full(len(p), -1, dtype=np.int64)
mit_b = np.array(['B' in k for k in kette])
for st, typen, beta, alter_von, alter_bis in (('kindergarten', 'B_kindergarten', None, 0, 99), ('schueler', 'B_schule', None, 0, 14),
                                              ('schueler', 'B_schule', 0.35, 15, 99), ('student', 'B_hochschule', None, 0, 99)):
    m = mit_b & (p['status'] == st).to_numpy() & (p['alter'].to_numpy() >= alter_von) & (p['alter'].to_numpy() <= alter_bis)
    k = kandidaten(M['ziele'][typen])
    if not m.any() or not len(k): continue
    j = ziehen(p['x'].to_numpy()[m], p['y'].to_numpy()[m], b['x'].to_numpy()[k], b['y'].to_numpy()[k], b['arbeitsplaetze'].to_numpy()[k],
               beta if beta is not None else M['ziele']['beta_km'][typen])
    ausb[np.flatnonzero(m)] = b['id'].to_numpy()[k[j]]

# Zeilen der Pläne aufbauen: zuerst Glieder ohne Ort für E/R/F/V, die im zweiten Durchgang gezogen werden
zeilen = []   # (person_idx, nr, akt, ort, ort_id, x, y)
for i, (kt, bt, ab) in enumerate(zip(p['kette'], p['betrieb'], ausb)):
    for nr, a in enumerate(kt.split('-')):
        if a == 'H': zeilen.append((i, nr, 'H', 'gebaeude', int(p['gebaeude'].iat[i]), p['x'].iat[i], p['y'].iat[i]))
        elif a == 'A':
            if bt >= 0: zeilen.append((i, nr, 'A', 'betrieb', int(bt), bpos['x'].get(bt), bpos['y'].get(bt)))
            else: zeilen.append((i, nr, 'A', 'aussen', -1, np.nan, np.nan))
        elif a == 'B':
            if ab >= 0: zeilen.append((i, nr, 'B', 'betrieb', int(ab), bpos['x'].get(ab), bpos['y'].get(ab)))
            else: zeilen.append((i, nr, 'B', 'aussen', -1, np.nan, np.nan))
        else: zeilen.append((i, nr, a, None, -1, np.nan, np.nan))
pl = pd.DataFrame(zeilen, columns=['pi', 'nr', 'aktivitaet', 'ort', 'ort_id', 'x', 'y'])
# Ausgangspunkt für Nebenziele: der vorige Ort (außerhalb: die Wohnung)
prev_x = pl['x'].shift(1).where(pl['nr'] > 0); prev_y = pl['y'].shift(1).where(pl['nr'] > 0)
wohn_x = p['x'].to_numpy()[pl['pi']]; wohn_y = p['y'].to_numpy()[pl['pi']]
prev_x = prev_x.fillna(pd.Series(wohn_x)).to_numpy(); prev_y = prev_y.fillna(pd.Series(wohn_y)).to_numpy()
for a in ('E', 'R', 'F'):
    m = (pl['aktivitaet'] == a).to_numpy()
    k = kandidaten(M['ziele'][a])
    if not m.any() or not len(k): continue
    j = ziehen(prev_x[m], prev_y[m], b['x'].to_numpy()[k], b['y'].to_numpy()[k], b['arbeitsplaetze'].to_numpy()[k], M['ziele']['beta_km'][a])
    idx = np.flatnonzero(m)
    pl.loc[idx, 'ort'] = 'betrieb'; pl.loc[idx, 'ort_id'] = b['id'].to_numpy()[k[j]]
    pl.loc[idx, 'x'] = b['x'].to_numpy()[k[j]]; pl.loc[idx, 'y'] = b['y'].to_numpy()[k[j]]
m = (pl['aktivitaet'] == 'V').to_numpy()
if m.any():
    wg = gw[gw['einwohner'] > 0]
    wx, wy = km(g['lon'].reindex(wg.index), g['lat'].reindex(wg.index))
    j = ziehen(prev_x[m], prev_y[m], wx, wy, wg['einwohner'].to_numpy().astype(float), M['ziele']['beta_km']['V'], block=600)
    idx = np.flatnonzero(m)
    pl.loc[idx, 'ort'] = 'gebaeude'; pl.loc[idx, 'ort_id'] = wg.index.to_numpy()[j]; pl.loc[idx, 'x'] = wx[j]; pl.loc[idx, 'y'] = wy[j]

# --- 4. Zeiten -------------------------------------------------------------------------------------------------
n = len(pl)
beginn = np.full(n, -1.0); ende = np.full(n, -1.0)
br = bpos['branche']
teil = np.where(p['geschlecht'].to_numpy() == 2, Z['teilzeit_anteil_frauen'], Z['teilzeit_anteil_maenner'])
teilzeit = rng.random(len(p)) < teil
grp = pl.groupby('pi', sort=False).indices
pi_arr, akt, xs, ys = pl['pi'].to_numpy(), pl['aktivitaet'].to_numpy(), pl['x'].to_numpy(), pl['y'].to_numpy()
ortid = pl['ort_id'].to_numpy()
status = p['status'].to_numpy(); kette_p = p['kette'].to_numpy()
weg = lambda i, j: (np.hypot(xs[i] - xs[j], ys[i] - ys[j]) / Z['weg_kmh'] + 5 / 60) if not (np.isnan(xs[i]) or np.isnan(xs[j])) else 0.5


def dauer_von(pi, r):
    a = akt[r]
    if a == 'A': return normal(Z['arbeit_dauer_teil'] if teilzeit[pi] else Z['arbeit_dauer_voll'], 1, 2, 12)[0]
    if a == 'B':
        st = status[pi]
        return normal(Z['kindergarten_dauer'] if st == 'kindergarten' else Z['hochschule_dauer'] if st == 'student' else Z['schule_dauer'], 1, 2, 10)[0]
    return normal(Z[a] if a in Z else [1, 0.5], 1, 0.15, 6)[0]


def erster_beginn(pi, r):
    a = akt[r]
    if a == 'A': return normal(Z['arbeit_beginn_gastro_handel'] if br.get(ortid[r]) in ('G-I', 'R-U') else Z['arbeit_beginn'], 1, 4.5, 14)[0]
    if a == 'B':
        st = status[pi]
        return normal(Z['kindergarten_beginn'] if st == 'kindergarten' else Z['hochschule_beginn'] if st == 'student' else Z['schule_beginn'], 1, 6, 14)[0]
    return normal(Z['erster_ausgang_ohne_anker'], 1, 7, 19)[0]


# Je Kette der Reihe nach: Aufbruch zu Hause = Beginn der ersten Aktivität - Weg; jede Aktivität beginnt nach
# Ende der vorigen + Weg; eine zweite Tour (nach einem Zwischenstopp zu Hause) beginnt am Abend
for pi, rows in grp.items():
    rows = np.sort(rows)
    beginn[rows[0]] = 0
    if len(rows) == 1: continue
    s1 = erster_beginn(pi, rows[1])
    ende[rows[0]] = max(0.0, s1 - weg(rows[0], rows[1]))
    for j in range(1, len(rows)):
        r, vor = rows[j], rows[j - 1]
        beginn[r] = ende[vor] + weg(vor, r)
        if j == len(rows) - 1: break   # letzter Halt: zu Hause bis Tagesende
        if akt[r] == 'H':   # Zwischenstopp zu Hause, danach zweite Tour am Abend
            nxt = rows[j + 1]
            start2 = max(beginn[r] + 0.5, normal(Z['abend_ausgang'], 1, 15, 22.5)[0])
            ende[r] = max(beginn[r] + 0.25, start2 - weg(r, nxt))
        else:
            ende[r] = min(beginn[r] + dauer_von(pi, r), 23.75)
beginn = np.minimum(beginn, 23.9); pl['beginn_min'] = np.round(beginn * 60).astype('int16')
pl['ende_min'] = np.where(ende < 0, -1, np.round(np.minimum(ende, 23.9) * 60)).astype('int16')

# Koordinaten zurück in WGS 84
inv = Transformer.from_crs(P.proj.epsg or 3035, 4326, always_xy=True)
lon, lat = inv.transform(pl['x'].to_numpy() * 1000, pl['y'].to_numpy() * 1000)
pl['lon'] = np.where(np.isnan(pl['x']), np.nan, np.round(lon, 6)); pl['lat'] = np.where(np.isnan(pl['y']), np.nan, np.round(lat, 6))
pl['person'] = p['id'].to_numpy()[pl['pi']]

# --- 5. Einpendler von außerhalb --------------------------------------------------------------------------------
ein = b[b['einpendler'] > 0]
basis = int(p['id'].max()) + 1 if len(p) else 0
e_rows = []
k = 0
for _, r in ein.iterrows():
    for _ in range(int(r['einpendler'])):
        bg = Z['arbeit_beginn_gastro_handel'] if r['branche'] in ('G-I', 'R-U') else Z['arbeit_beginn']
        s = normal(bg, 1, 4.5, 14)[0]; d = normal(Z['arbeit_dauer_voll'], 1, 3, 12)[0]
        pid = basis + k; k += 1
        e_rows += [(pid, 0, 'H', 'aussen', -1, np.nan, np.nan, 0, int(round((s - 0.6) * 60))),
                   (pid, 1, 'A', 'betrieb', int(r['id']), r['lon'], r['lat'], int(round(s * 60)), int(round(min(s + d, 23.75) * 60))),
                   (pid, 2, 'H', 'aussen', -1, np.nan, np.nan, int(round((min(s + d, 23.75) + 0.6) * 60)), -1)]
e = pd.DataFrame(e_rows, columns=['person', 'nr', 'aktivitaet', 'ort', 'ort_id', 'lon', 'lat', 'beginn_min', 'ende_min'])
spalten = ['person', 'nr', 'aktivitaet', 'ort', 'ort_id', 'lon', 'lat', 'beginn_min', 'ende_min']
out = pd.concat([pl[spalten], e], ignore_index=True)
out = out.astype({'person': 'int64', 'nr': 'int8', 'ort_id': 'int64', 'beginn_min': 'int16', 'ende_min': 'int16'})
out['ort'] = out['ort'].fillna('aussen')
out.to_parquet(P.daten('plaene.parquet'), compression='zstd', index=False)

# --- Prüfung ---------------------------------------------------------------------------------------------------
wege = (out.groupby('person').size() - 1)
ewo = wege[wege.index < basis]
d_wege = []
for pi, rows in grp.items():
    rows = np.sort(rows)
    for r0, r1 in zip(rows[:-1], rows[1:]):
        if not (np.isnan(xs[r0]) or np.isnan(xs[r1])): d_wege.append((akt[r1], np.hypot(xs[r0] - xs[r1], ys[r0] - ys[r1])))
dw = pd.DataFrame(d_wege, columns=['zweck', 'km'])
abf = out[(out['ende_min'] >= 0)].groupby(out['ende_min'] // 60).size()
pr = {'personen': int(len(p)), 'einpendler': int(k), 'wege_je_person': round(float(ewo.mean()), 2),
      'anteil_ausser_haus': round(float((ewo > 0).mean()), 3),
      'wege_je_mobiler_person': round(float(ewo[ewo > 0].mean()), 2),
      'zwecke': {k_: int(v) for k_, v in out[out['nr'] > 0]['aktivitaet'].value_counts().items()},
      'luftlinie_km_median': {z: round(float(v), 2) for z, v in dw.groupby('zweck')['km'].median().items()},
      'aufbrueche_je_stunde': {int(h): int(v) for h, v in abf.items()}}
json.dump(pr, open(P.daten('plaene_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"{pr['personen']} Personen + {pr['einpendler']} Einpendler | {pr['wege_je_person']} Wege je Person ({pr['anteil_ausser_haus']:.0%} außer Haus, "
      f"{pr['wege_je_mobiler_person']} je mobiler Person) | Luftlinie Median je Zweck: {pr['luftlinie_km_median']}")
