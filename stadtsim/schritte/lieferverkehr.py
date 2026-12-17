"""Lkw-Lieferverkehr (über 3,5 t) aus den Güterströmen der Betriebe (Phase E).

Aufruf: python -m stadtsim.schritte.lieferverkehr <stadt>   ->  daten/kfz_lkw.parquet (wie kfz_fahrten, art lkw, lkw = 1)
                                                                    daten/lieferverkehr_pruefung.json

1. Tonnen je Euro Güterstrom (Stufe B): Tonnen im Straßengüterverkehr österreichischer Lkw (Inland, Empfang, Versand; letzte
   vier Quartale, Statistik Austria OGD) geteilt durch das Güteraufkommen der Gütergruppen 01–33 (Input-Output-Tabelle 2021,
   fortgeschrieben mit dem Produktionswert der Industrie). Ausländische Lkw fehlen in der Statistik: eher zu wenig.
2. Güterströme je Betrieb (Schritt wirtschaft): Wareneingang von außerhalb, Lieferungen zwischen Betrieben im Gebiet,
   Warenausgang nach außerhalb.
3. Fahrten je Werktag = Tonnen / Werktage / mittlere Zuladung, dazu Leerfahrten ([lieferverkehr] in vorgaben/wirtschaft.toml,
   Stufe L/S). Lieferungen im Gebiet vom Produzenten (Gewicht Warenausgang · exp(-beta · km)) zum Empfänger; Fahrten über die
   Gebietsgrenze über eine Umlandzone (fast nur nach Einwohnern: Richtung) und stadtsim.anbindung.
Durchgangsverkehr der Lkw (Transit auf der Autobahn) ergänzt verkehr_sim aus den Lkw-Zählungen der Kordonstellen.
"""
import json, re, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
from stadtsim import umland
from stadtsim.anbindung import Anbindung
from stadtsim.umland import zu3035
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
CODE = Path(__file__).resolve().parent.parent
LV = tomllib.load(open(CODE / 'vorgaben' / 'wirtschaft.toml', 'rb'))['lieferverkehr']
_vt = tomllib.load(open(CODE / 'vorgaben' / 'verkehr.toml', 'rb')); U = _vt['umland']
NAT = STAEDTE / '_national' / 'AT'
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'lieferverkehr')])

# --- 1. Tonnen je Euro ---------------------------------------------------------------------------------------------------
import pyarrow.parquet as pq
_t = pq.read_table(NAT / 'gueterverkehr.parquet'); gvk = _t.to_pandas()
quartale = (_t.schema.metadata or {}).get(b'quartale', b'').decode()
tonnen_at = float(gvk.loc[gvk['verkehrsart'].isin(['Inlandsverkehr', 'Empfang', 'Versand']), 'tonnen'].sum())
io = pd.read_parquet(NAT / 'io_tabelle.parquet').set_index('zeile')
gueter = [c for c in io.columns if re.match(r'^\d\d', c) and int(c[:2]) <= 33]
vgr = pd.read_parquet(NAT / 'vgr_branchen.parquet')
j = int(vgr['jahr'].max())
fort = vgr[(vgr['jahr'] == j) & (vgr['branche'] == 'B-E')]['produktion_mio'].sum() / vgr[(vgr['jahr'] == 2021) & (vgr['branche'] == 'B-E')]['produktion_mio'].sum()
aufkommen_eur = float(io.loc['Aufkommen nach Gütern', gueter].sum()) * 1e6 * fort
tau = tonnen_at / aufkommen_eur                                       # t je Euro

# --- 2. Güterströme je Betrieb ---------------------------------------------------------------------------------------------
b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['id', 'lon', 'lat', 'branche'])
bil = pd.read_parquet(P.daten('betriebe_bilanz.parquet'), columns=['id', 'gueter_ein', 'gueter_ein_regional', 'gueter_aus', 'gueter_aus_regional'])
b = b.merge(bil, on='id')
K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
kx, ky = (np.asarray(a) for a in zu3035.transform(K['lon'].to_numpy(), K['lat'].to_numpy()))
lokal = L[~L['klasse'].isin(['motorway', 'motorway_link', 'trunk_link'])]
ok = np.zeros(len(K), bool); ok[lokal['von']] = True; ok[lokal['nach']] = True; ok &= ~K['rand'].to_numpy()
idx_ok = np.flatnonzero(ok); baum = cKDTree(np.column_stack([kx[idx_ok], ky[idx_ok]]))
bx, by = (np.asarray(a) for a in zu3035.transform(b['lon'].to_numpy(), b['lat'].to_numpy()))
knoten = idx_ok[baum.query(np.column_stack([bx, by]))[1]]
A = Anbindung(K, L, kx, ky, _vt['anbindung'], rng)
Z = umland.zonen(P, U['radius_km'], U['zone_km'])
zgew = Z['ew'].to_numpy(float) * np.where(Z['land'].to_numpy() == P.cfg.get('land'), 1.0, U['grenze_faktor'])

fahrten_je_t = (1 + LV['leerfahrten']) / LV['zuladung_t'] / LV['werktage']   # Fahrten je Werktag je Tonne im Jahr
t_ein = tau * (b['gueter_ein'] - b['gueter_ein_regional']).clip(lower=0).to_numpy()
t_lok = tau * b['gueter_ein_regional'].to_numpy()
t_aus = tau * (b['gueter_aus'] - b['gueter_aus_regional']).clip(lower=0).to_numpy()
n_ein = rng.poisson(t_ein * fahrten_je_t); n_lok = rng.poisson(t_lok * fahrten_je_t); n_aus = rng.poisson(t_aus * fahrten_je_t)

gang = np.array(LV['tagesgang'], float); gang /= gang.sum()
zeit = lambda n: (rng.choice(24, n, p=gang) * 3600 + rng.integers(0, 3600, n)).astype(np.int64)


def zonen_ziehen(n):
    if not len(Z): return np.full(n, bx.mean()), np.full(n, by.mean())
    d = np.hypot(Z['x'].to_numpy() - bx.mean(), Z['y'].to_numpy() - by.mean()) / 1000
    w = zgew * np.exp(-LV['beta_herkunft_km'] * d)
    z = rng.choice(len(Z), n, p=w / w.sum())
    return Z['x'].to_numpy()[z], Z['y'].to_numpy()[z]


teile = []
# Wareneingang von außerhalb und Warenausgang nach außerhalb
for n_, richtung in ((n_ein, 'ein'), (n_aus, 'aus')):
    i = np.repeat(np.arange(len(b)), n_)
    if not len(i): continue
    qx, qy = zonen_ziehen(len(i))
    if richtung == 'ein': von, nach = A.einfahrt(knoten[i], qx, qy), knoten[i]
    else: von, nach = knoten[i], A.ausfahrt(knoten[i], qx, qy)
    teile.append(pd.DataFrame({'von': von, 'nach': nach, 'abfahrt_s': zeit(len(i))}))
# Lieferungen im Gebiet: vom Produzenten (Warenausgang im Gebiet · exp(-beta · km)) zum Empfänger
prod = np.flatnonzero(b['gueter_aus_regional'].to_numpy() > 0)
i = np.repeat(np.arange(len(b)), n_lok)
if len(i) and len(prod):
    wp = b['gueter_aus_regional'].to_numpy(float)[prod]
    quelle = np.empty(len(i), np.int64)
    for a in range(0, len(i), 2000):
        s = slice(a, a + 2000)
        d = np.hypot(bx[i[s]][:, None] - bx[prod][None, :], by[i[s]][:, None] - by[prod][None, :]) / 1000
        u = np.log(wp)[None, :] - LV['beta_lokal_km'] * d + rng.gumbel(size=d.shape)
        quelle[s] = prod[np.argmax(u, axis=1)]
    teile.append(pd.DataFrame({'von': knoten[quelle], 'nach': knoten[i], 'abfahrt_s': zeit(len(i))}))
f = pd.concat(teile, ignore_index=True) if teile else pd.DataFrame(columns=['von', 'nach', 'abfahrt_s'])
f = f[f['von'] != f['nach']].reset_index(drop=True)
f['abfahrt_s'] = f['abfahrt_s'].clip(0, 26 * 3600).astype(np.int32)
f.insert(0, 'person', np.int64(-5)); f['art'] = 'lkw'; f['lkw'] = np.uint8(1)
f = f.astype({'von': 'int64', 'nach': 'int64'})
f.to_parquet(P.daten('kfz_lkw.parquet'), index=False)
pr = {'tonnen_je_mio_eur': round(tau * 1e6, 1), 'tonnen_at': round(tonnen_at), 'quartale': quartale,
      'tonnen_gebiet_jahr': round(float(t_ein.sum() + t_lok.sum() + t_aus.sum())), 'fahrten': int(len(f)),
      'fahrten_ein': int(n_ein.sum()), 'fahrten_aus': int(n_aus.sum()), 'fahrten_im_gebiet': int(n_lok.sum()), 'stufe': 'B/L'}
json.dump(pr, open(P.daten('lieferverkehr_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"Lieferverkehr: {tau * 1e6:.0f} t je Mio. € Güterstrom | {pr['tonnen_gebiet_jahr'] / 1e6:.1f} Mio. t im Jahr | {len(f)} Lkw-Fahrten je Werktag "
      f"(ein {pr['fahrten_ein']}, aus {pr['fahrten_aus']}, im Gebiet {pr['fahrten_im_gebiet']}, mit Leerfahrten)")
