"""Erwerbsstatus je Person und Jobvergabe (wer arbeitet wo).

Aufruf: python -m stadtsim.schritte.arbeit <stadt>
    -> daten/personen_arbeit.parquet    id (Person), status, betrieb (-1 = keiner oder außerhalb), arbeitsgemeinde
    -> daten/betriebe_besetzung.parquet id (Betrieb), besetzt (Personen aus dem Gebiet), einpendler (von außerhalb)
    -> daten/arbeit_pruefung.json

Status: kleinkind (0–2), kindergarten (3–5), schueler (6–14 und Nichterwerbspersonen bis 18), erwerbstaetig, arbeitslos,
student, pension, haushalt.
1. Erwerbspersonen: Quote nach Alter × Geschlecht (AT: Erwerbsprognose des Bundeslands; DE: Zensus, Verteilung der
   Erwerbstätigen auf Alter × Geschlecht), je Gemeinde so skaliert, dass die amtliche Zahl der Erwerbstätigen stimmt
   (AT: Erwerbstätigenquote 15–64; DE: Erwerbstätige ab 15). Arbeitslos nach der Arbeitslosenquote (AT) bzw. dem
   Anteil der Erwerbslosen (DE).
2. Pendlerströme zwischen Gemeinden: doppelt beschränktes Gravitationsmodell (Furness-Verfahren) mit Außenzone für Wege
   über die Gebietsgrenze. AT: der Anteil, der in der Wohngemeinde arbeitet, ist amtlich vorgegeben (1 − Auspendler).
3. In der Zielgemeinde wählt jede Person einen Betrieb nach freien Plätzen und Entfernung.
"""
import json, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from pyproj import Transformer
from stadtsim.profil import aus_argv

P = aus_argv()
V = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'betriebe.toml', 'rb'))
PE = V['pendeln']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'arbeit')])
am = P.json('daten', 'arbeitsmarkt.json')['gemeinden']
p = pd.read_parquet(P.daten('personen.parquet'))
h = pd.read_parquet(P.daten('haushalte.parquet'), columns=['id', 'gemeinde'])
p = p.merge(h.rename(columns={'id': 'haushalt'}), on='haushalt', how='left')
g = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat']).set_index('id')
b = pd.read_parquet(P.daten('betriebe.parquet'))
b = b[b['arbeitsplaetze'] > 0].reset_index(drop=True)
proj = Transformer.from_crs(4326, P.proj.epsg or 3035, always_xy=True)
px, py = proj.transform(g['lon'].reindex(p['gebaeude']).to_numpy(), g['lat'].reindex(p['gebaeude']).to_numpy())
p['x'], p['y'] = px / 1000, py / 1000
b['x'], b['y'] = [v / 1000 for v in proj.transform(b['lon'].to_numpy(), b['lat'].to_numpy())]
alter = p['alter'].to_numpy(); sex = p['geschlecht'].to_numpy()

# --- 1. Erwerbsstatus ------------------------------------------------------------------------------------------
status = np.full(len(p), 'haushalt', dtype=object)
ep = np.zeros(len(p), bool); prob = np.zeros(len(p))
pruef_g = {}
for nm, a in am.items():
    m = (p['gemeinde'] == nm).to_numpy()
    if not m.any(): continue
    if a['land'] == 'AT':
        q = a['erwerbsquoten']; grenzen = np.array(q['alter_von'])
        idx = np.clip(np.searchsorted(grenzen, alter[m], side='right') - 1, 0, len(grenzen) - 1)
        quote = np.where(alter[m] < 15, 0, np.where(sex[m] == 1, np.array(q['m'])[idx], np.array(q['w'])[idx]))
        alq = a.get('arbeitslosenquote') or 0
        im = (alter[m] >= 15) & (alter[m] <= 64)
        soll_et = (a.get('erwerbstaetigenquote_15_64') or 0) * im.sum()
        ist_et = (quote[im] * (1 - alq)).sum()
        f = soll_et / ist_et if ist_et > 0 and soll_et > 0 else 1.0
        prob[m] = np.minimum(0.98, quote * f); alq_v = alq; ziel = soll_et; bezug = 'Erwerbstätige 15–64 (amtliche Quote)'
    else:
        q = a['erwerbstaetige_nach_alter']; grenzen = np.array(q['alter_von'])
        idx = np.clip(np.searchsorted(grenzen, alter[m], side='right') - 1, 0, len(grenzen) - 1)
        et = np.where(sex[m] == 1, np.array([v or 0 for v in q['m']], float)[idx], np.array([v or 0 for v in q['w']], float)[idx])
        # Bevölkerung der Gemeinde in derselben Klasse -> Quote; Summe auf den Anteil der Erwerbstätigen ab 15 skaliert
        klasse = idx * 2 + (sex[m] - 1)
        n_kl = np.bincount(klasse[alter[m] >= 15], minlength=len(grenzen) * 2)
        quote = np.where(alter[m] < 15, 0, et / np.maximum(n_kl[klasse], 1))
        alq_v = a['erwerbslose_anteil_15plus'] / max(a['erwerbstaetige_anteil_15plus'] + a['erwerbslose_anteil_15plus'], 1e-9)
        ziel = a['erwerbstaetige_anteil_15plus'] * (alter[m] >= 15).sum()
        f = ziel / max((quote * (alter[m] >= 15)).sum(), 1e-9)
        prob[m] = np.minimum(0.98, quote * f / max(1 - alq_v, 1e-9)); bezug = 'Erwerbstätige ab 15 (Zensus)'
    ep[m] = rng.random(m.sum()) < prob[m]
    arbeitslos = ep[m] & (rng.random(m.sum()) < alq_v)
    s_m = np.where(ep[m], np.where(arbeitslos, 'arbeitslos', 'erwerbstaetig'), 'haushalt').astype(object)
    am_ = alter[m]
    s_m[(~ep[m]) & (am_ >= PE['pension_ab'])] = 'pension'
    s_m[(~ep[m]) & (am_ >= PE['student_alter'][0]) & (am_ <= PE['student_alter'][1])] = 'student'
    s_m[(~ep[m]) & (am_ >= 15) & (am_ < PE['student_alter'][0])] = 'schueler'
    s_m[am_ < 15] = np.where(am_[am_ < 15] < 3, 'kleinkind', np.where(am_[am_ < 15] < 6, 'kindergarten', 'schueler'))
    status[m] = s_m
    vgl = ((am_ >= 15) & (am_ <= 64)) if a['land'] == 'AT' else (am_ >= 15)   # gleiche Altersabgrenzung wie das Ziel
    pruef_g[nm] = {'erwerbstaetige': int((s_m == 'erwerbstaetig').sum()), 'erwerbstaetige_vergleich': int(((s_m == 'erwerbstaetig') & vgl).sum()),
                   'erwerbstaetige_ziel': round(ziel), 'bezug': bezug,
                   'arbeitslose': int((s_m == 'arbeitslos').sum())}
p['status'] = status

# --- 2. Pendlerströme zwischen Gemeinden -------------------------------------------------------------------------
arb = p[p['status'] == 'erwerbstaetig']
gem = sorted(set(arb['gemeinde'].dropna()) | set(b['gemeinde']))
zi = {n: i for i, n in enumerate(gem)}; A = len(gem)   # Index A = Außenzone
W = np.zeros(A + 1); J = np.zeros(A + 1)
for n, c in arb.groupby('gemeinde').size().items(): W[zi[n]] = c
for n, c in b.groupby('gemeinde')['arbeitsplaetze'].sum().items(): J[zi[n]] = c
# Schwerpunkte (Wohnorte bzw. Arbeitsplätze) und Entfernungen
cx = np.array([np.average(np.r_[arb.loc[arb['gemeinde'] == n, 'x'], b.loc[b['gemeinde'] == n, 'x']]) for n in gem])
cy = np.array([np.average(np.r_[arb.loc[arb['gemeinde'] == n, 'y'], b.loc[b['gemeinde'] == n, 'y']]) for n in gem])
D = np.hypot(cx[:, None] - cx[None, :], cy[:, None] - cy[None, :])
D = np.pad(D, ((0, 1), (0, 1)), constant_values=PE['aussen_entfernung_km'])
np.fill_diagonal(D, 0)
# Außenzone: Einpendler füllen, was die Wohnbevölkerung nicht füllt; Auspendler nach außen ergeben sich aus dem Modell
innen = np.zeros((A + 1, A + 1), bool); innen[:A, :A] = True
# feste Diagonale (AT): Anteil, der in der Wohngemeinde arbeitet
fest = np.full(A + 1, np.nan)
for n, i in zi.items():
    a = am.get(n, {})
    if a.get('auspendler_anteil') is not None: fest[i] = W[i] * (1 - a['auspendler_anteil'])
fest = np.where(np.isnan(fest), np.nan, np.minimum(fest, J))
K = np.exp(-PE['beta_gemeinden_km'] * D)
for i in range(A + 1):
    if not np.isnan(fest[i]): K[i, i] = 0   # Diagonale wird fest gesetzt
row = W - np.nan_to_num(fest); col = J - np.nan_to_num(fest)
row[A] = max(0.0, col[:A].sum() - row[:A].sum() * 0.85)   # Einpendler: Lücke zwischen Arbeitsplätzen und Arbeitenden
col[A] = max(0.0, row.sum() - col[:A].sum())               # Auspendler nach außen gleichen aus
K[A, A] = 0
T = K.copy()
for _ in range(200):
    T *= (row / np.maximum(T.sum(1), 1e-12))[:, None]
    T *= (col / np.maximum(T.sum(0), 1e-12))[None, :]
for i in range(A):
    if not np.isnan(fest[i]): T[i, i] = fest[i]

# --- 3. Betrieb je Person ----------------------------------------------------------------------------------------
frei = b['arbeitsplaetze'].to_numpy().astype(float).copy()
betrieb = np.full(len(p), -1, dtype=np.int64); arbeitsgem = np.full(len(p), None, dtype=object)
b_idx = {n: np.flatnonzero((b['gemeinde'] == n).to_numpy()) for n in gem}
for n, i in zi.items():
    wer = np.flatnonzero(((p['status'] == 'erwerbstaetig') & (p['gemeinde'] == n)).to_numpy())
    if not len(wer): continue
    pz = T[i] / T[i].sum() if T[i].sum() > 0 else np.eye(A + 1)[i]
    ziel_z = rng.choice(A + 1, size=len(wer), p=pz)
    for z in np.unique(ziel_z):
        pers = wer[ziel_z == z]
        if z == A: arbeitsgem[pers] = 'außerhalb'; continue
        kand = b_idx[gem[z]]
        for k in range(0, len(pers), 400):
            teil = pers[k:k + 400]
            d = np.hypot(p['x'].to_numpy()[teil, None] - b['x'].to_numpy()[None, kand], p['y'].to_numpy()[teil, None] - b['y'].to_numpy()[None, kand])
            w = np.exp(-PE['beta_betrieb_km'] * d) * frei[kand][None, :]
            for r, pi in enumerate(teil):
                s = w[r].sum()
                if s <= 0: arbeitsgem[pi] = 'außerhalb'; continue
                j = rng.choice(len(kand), p=w[r] / s)
                betrieb[pi] = b['id'].iat[kand[j]]; arbeitsgem[pi] = gem[z]
                frei[kand[j]] -= 1; w[:, j] *= max(frei[kand[j]], 0) / max(frei[kand[j]] + 1, 1)

out = pd.DataFrame({'id': p['id'], 'status': p['status'], 'betrieb': betrieb, 'arbeitsgemeinde': arbeitsgem})
out.to_parquet(P.daten('personen_arbeit.parquet'), compression='zstd', index=False)
besetzt = pd.Series(betrieb[betrieb >= 0]).value_counts()
bb = pd.DataFrame({'id': b['id'], 'besetzt': b['id'].map(besetzt).fillna(0).astype('int32')})
bb['einpendler'] = (b['arbeitsplaetze'] - bb['besetzt']).clip(lower=0).astype('int32')
bb.to_parquet(P.daten('betriebe_besetzung.parquet'), compression='zstd', index=False)

# --- Prüfung -----------------------------------------------------------------------------------------------------
for n, v in pruef_g.items():
    wer = (p['gemeinde'] == n) & (p['status'] == 'erwerbstaetig')
    if wer.sum():
        v['auspendler_anteil'] = round(float((arbeitsgem[wer.to_numpy()] != n).mean()), 3)
        a = am.get(n, {})
        if a.get('auspendler_anteil') is not None: v['auspendler_anteil_amtlich'] = a['auspendler_anteil']
bx = b.set_index('id')
mb = betrieb >= 0
dist = np.hypot(p['x'].to_numpy()[mb] - bx['x'].reindex(betrieb[mb]).to_numpy(), p['y'].to_numpy()[mb] - bx['y'].reindex(betrieb[mb]).to_numpy())
pr = {'status': {k: int(v) for k, v in p['status'].value_counts().items()},
      'erwerbstaetige': int((p['status'] == 'erwerbstaetig').sum()), 'mit_betrieb_im_gebiet': int(mb.sum()),
      'auspendler_nach_aussen': int((arbeitsgem == 'außerhalb').sum()), 'arbeitsplaetze': int(b['arbeitsplaetze'].sum()),
      'einpendler_von_aussen': int(bb['einpendler'].sum()), 'arbeitsweg_km_median': round(float(np.median(dist)), 2) if len(dist) else None,
      'arbeitsweg_km_mittel': round(float(dist.mean()), 2) if len(dist) else None, 'gemeinden': pruef_g}
ap = [(v['auspendler_anteil'], v['auspendler_anteil_amtlich'], v['erwerbstaetige']) for v in pruef_g.values() if 'auspendler_anteil_amtlich' in v]
if ap: pr['auspendler_abweichung_pp'] = round(100 * sum(abs(a - b_) * n for a, b_, n in ap) / sum(n for *_, n in ap), 2)
et = [(v['erwerbstaetige_vergleich'], v['erwerbstaetige_ziel']) for v in pruef_g.values()]
pr['erwerbstaetige_abweichung'] = round(sum(abs(a - b_) for a, b_ in et) / max(sum(b_ for _, b_ in et), 1), 4)
json.dump(pr, open(P.daten('arbeit_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"{pr['erwerbstaetige']} Erwerbstätige (Abweichung {100 * pr['erwerbstaetige_abweichung']:.1f} %), {pr['mit_betrieb_im_gebiet']} mit Betrieb im Gebiet, "
      f"{pr['auspendler_nach_aussen']} nach außen | {pr['arbeitsplaetze']} Arbeitsplätze, {pr['einpendler_von_aussen']} durch Einpendler | "
      f"Arbeitsweg Median {pr['arbeitsweg_km_median']} km" + (f" | Auspendleranteil weicht im Mittel {pr['auspendler_abweichung_pp']} Prozentpunkte ab" if ap else ''))
