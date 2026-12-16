"""Verkehrssimulation (Rust-Kern, stadtsim-verkehr) und Prüfung an den Zählstellen.

Aufruf: python -m stadtsim.schritte.verkehr_sim <stadt>
    -> daten/verkehr_sim.parquet      je Strecke Einfahrten (b0..b23) und mittlere Fahrzeit (t0..t23) je Stunde
    -> daten/verkehr_pruefung.json    Vergleich mit den Zählstellen, Kennzahlen der Simulation

1. Lauf mit den Kfz-Fahrten der Tagespläne (Schritt kfz_nachfrage) und dem Regionalverkehr (Schritt umland_nachfrage).
2. Durchgangsverkehr (Kordonzählung): Je offenes Autobahnende am Netzrand wird die nächstgelegene Autobahn-Zählstelle
   als Kordonquerschnitt genommen. Die Lücke zwischen gezählten Pkw und simulierten Fahrzeugen dort wird als Verkehr
   zwischen den Autobahnenden ergänzt (Fahrtenmatrix aus den Lücken, nicht-negative kleinste Quadrate); Tagesgang wie
   der Ein- und Ausfahrtsverkehr der Tagespläne.
3. Zweiter Lauf mit Durchgangsverkehr. Geprüft wird an allen übrigen Zählstellen ohne Anpassung: Pkw je Werktag
   (JDTV minus Lkw) im Querschnitt beider Richtungen gegen die simulierten Fahrzeuge.
Lkw und Lieferverkehr fehlen bis Phase E.
"""
import json, subprocess, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import nnls
from scipy.spatial import cKDTree
from stadtsim.profil import aus_argv, WURZEL

P = aus_argv()
V = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'verkehr.toml', 'rb'))['verkehr_sim']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'verkehr_sim')])
BIN = WURZEL / 'kern' / 'target' / 'release' / 'stadtsim-verkehr'
import shutil
if shutil.which('cargo'):   # baut nur neu, wenn sich der Kern geändert hat
    subprocess.run(['cargo', 'build', '--release', '--quiet', '--bin', 'stadtsim-verkehr'], cwd=WURZEL / 'kern', check=True)
K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
F = pd.read_parquet(P.daten('kfz_fahrten.parquet'))
# Regionalverkehr der Umlandbewohner (umland_nachfrage), Wirtschaftsverkehr und Touristen, soweit gebaut
for zusatz in ('kfz_umland.parquet', 'kfz_wirtschaft.parquet', 'kfz_touristen.parquet'):
    if P.daten(zusatz).exists():
        F = pd.concat([F, pd.read_parquet(P.daten(zusatz))], ignore_index=True)
F['id'] = np.arange(len(F), dtype=np.int64)
tmp = P.daten('verkehr_sim.parquet')
ROUTEN = P.daten('kfz_routen.parquet')   # je Fahrt die Strecken der Route (für Auswertung und Partikel in der App)


def lauf(fahrten, durchlaeufe):
    datei = P.daten('kfz_fahrten_lauf.parquet')
    fahrten.to_parquet(datei, index=False)
    r = subprocess.run([str(BIN), str(P.daten('strassen_links.parquet')), str(datei), str(tmp), '--durchlaeufe', str(durchlaeufe),
                        '--seed', str(P.cfg['synthese']['seed']), '--routen', str(ROUTEN)], capture_output=True, text=True, check=True)
    datei.unlink()
    for z in r.stderr.strip().splitlines()[-2:]: print('  ', z)
    s = pd.read_parquet(tmp)
    return s, json.loads(r.stdout)


# --- Zählstellen den Strecken zuordnen ---------------------------------------------------------------------------
zs = P.json('daten', 'traffic.json') if P.daten('traffic.json').exists() else []
import shapely
linien = np.array([shapely.LineString(np.column_stack(P.proj.xy(np.array(lo), np.array(la)))) for lo, la in zip(L['lon'], L['lat'])])
baum = shapely.STRtree(linien)
haupt = L['klasse'].isin(['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential']).to_numpy() & \
    ~L['klasse'].str.endswith('_link').to_numpy()
norm = lambda r: str(r).replace(' ', '').upper().split(';')[0]


def querschnitt(s):
    """Querschnitte der Zählstelle als Paare (Strecke, Gegenrichtung). Erstes Paar: nächste Strecke mit passender
    Straßennummer am Standort. Liegt der Zählabschnitt bei (paths), alle Paare auf ihm bis [verkehr_sim].abschnitt_m
    vom Standort: Der Standort liegt oft an einer Kreuzung oder Gabelung, wo ein einzelner Ast nicht den gezählten
    Querschnitt trifft (z. B. Amraser-See-Straße an der Anschlussstelle Innsbruck-Ost). Verglichen wird dann mit dem
    Median der Querschnitte entlang des Abschnitts."""
    x, y = P.proj.xy(s['pos'][1], s['pos'][0])
    teile = s['road'].split()
    ref = norm(teile[0] + teile[1]) if len(teile) > 1 else ''
    pt = shapely.Point(x, y)
    R = max(300, V['abschnitt_m'])
    nah = baum.query(pt, predicate='dwithin', distance=R)
    d = np.full(len(L), np.inf); d[nah] = shapely.distance(linien[nah], pt)
    kand = np.flatnonzero(haupt & (d < 300) & (L['ref'].map(norm).to_numpy() == ref))
    if not len(kand): kand = np.flatnonzero(haupt & (d < 60))
    if not len(kand): return [], []
    pfade = [shapely.LineString(np.column_stack(P.proj.xy(np.array([c[1] for c in q['c']]), np.array([c[0] for c in q['c']]))))
             for q in s.get('paths') or [] if len(q.get('c', [])) >= 2]
    entlang = np.array([], int)
    if pfade:
        weit = np.flatnonzero(haupt & (d < V['abschnitt_m']) & (L['ref'].map(norm).to_numpy() == ref)) if ref else kand
        mitte = shapely.line_interpolate_point(linien[weit], 0.5, normalized=True)
        entlang = weit[shapely.distance(mitte, shapely.MultiLineString(pfade)) < 25]
        nahe = np.intersect1d(kand, entlang)
        if len(nahe): kand = nahe

    def richtung(i): return np.arctan2(L['lat'].iat[i][-1] - L['lat'].iat[i][0], L['lon'].iat[i][-1] - L['lon'].iat[i][0])

    def paar(a, pool):
        g = int(L['gegenrichtung'].iat[a])
        if g >= 0: return (a, g)
        ra = richtung(a)   # getrennte Fahrbahnen: nächste Strecke mit entgegengesetzter Richtung
        mid = shapely.line_interpolate_point(linien[a], 0.5, normalized=True)
        gegen = [i for i in pool if i != a and np.cos(richtung(i) - ra) < -0.5]
        if not gegen: return (a,)
        return (a, min(gegen, key=lambda i: shapely.distance(linien[i], mid)))
    erstes = paar(kand[np.argmin(d[kand])], kand)
    alle = {tuple(sorted(paar(a, entlang))) for a in entlang} if len(entlang) else set()
    alle = [list(p) for p in alle if len(p) == len(erstes)] or [list(erstes)]
    return list(erstes), alle


stellen = []
for s in zs:
    q, abschnitt = querschnitt(s)
    if q: stellen.append({'id': s['id'], 'name': s['name'], 'road': s['road'], 'pkw': s['jdtv'] - s.get('lkw', 0), 'kfz': s['jdtv'], 'strecken': q,
                          'abschnitt': abschnitt, 'autobahn': bool(L['klasse'].iat[q[0]] == 'motorway')})
print(len(stellen), 'von', len(zs), 'Zählstellen einem Querschnitt zugeordnet')

# --- 1. Lauf ohne Durchgangsverkehr -----------------------------------------------------------------------------------
s1, info1 = lauf(F, V['durchlaeufe'])
dtv1 = s1[[f'b{h}' for h in range(24)]].to_numpy().sum(1).astype(np.int64)

# --- 2. Kordon: Autobahnenden am Rand und die nächste Autobahn-Zählstelle je Ende -------------------------------------
mw = L[L['klasse'] == 'motorway']
rand_mw = K[K['rand'] & K['id'].isin(set(mw['von']) | set(mw['nach']))]
kx, ky = P.proj.xy(rand_mw['lon'].to_numpy(), rand_mw['lat'].to_numpy())
# Enden zusammenfassen, die nah beieinander liegen (beide Fahrtrichtungen derselben Autobahn)
enden = []
for i, (x, y) in enumerate(zip(np.asarray(kx), np.asarray(ky))):
    for e in enden:
        if np.hypot(e['x'] - x, e['y'] - y) < 1500: e['knoten'].append(int(rand_mw['id'].iat[i])); break
    else: enden.append({'x': x, 'y': y, 'knoten': [int(rand_mw['id'].iat[i])]})
ab_stellen = [s for s in stellen if s['autobahn']]
kordon = {}
for k, e in enumerate(enden):
    if not ab_stellen: break
    sx = [P.proj.xy(z['pos'][1], z['pos'][0]) for z in zs if z['id'] in {s['id'] for s in ab_stellen}]
    d = [np.hypot(e['x'] - x_, e['y'] - y_) for x_, y_ in sx]
    j = int(np.argmin(d))
    if d[j] < V['kordon_max_km'] * 1000: kordon[k] = ab_stellen[j]
luecke = {k: max(0.0, s['pkw'] - dtv1[s['strecken']].sum()) for k, s in kordon.items()}
durch = pd.DataFrame(columns=F.columns)
if len(luecke) >= 2:
    ks = sorted(luecke); paare = [(a, b) for i, a in enumerate(ks) for b in ks[i + 1:]]
    A = np.array([[2.0 if k in p else 0.0 for p in paare] for k in ks]); y = np.array([luecke[k] for k in ks])
    T, _ = nnls(A, y)   # je Paar Fahrten je Richtung; Querschnitt zählt beide Richtungen
    # Tagesgang wie der Verkehr über die Gebietsgrenze
    ue = F[F['art'].isin(['ein', 'aus'])]['abfahrt_s'].to_numpy()
    zeilen = []
    ein_k = set(K.loc[K['einfahrt'], 'id']); aus_k = set(K.loc[K['ausfahrt'], 'id'])
    for (a, b), t in zip(paare, T):
        for von_e, nach_e in ((a, b), (b, a)):
            v_k = [k for k in enden[von_e]['knoten'] if k in ein_k]; n_k = [k for k in enden[nach_e]['knoten'] if k in aus_k]
            if not v_k or not n_k: continue
            n = int(round(t))
            zeilen.append(pd.DataFrame({'person': -1, 'von': rng.choice(v_k, n), 'nach': rng.choice(n_k, n),
                                        'abfahrt_s': rng.choice(ue, n).astype(np.int32), 'art': 'durch'}))
    if zeilen:
        durch = pd.concat(zeilen, ignore_index=True)
print(f"Kordon: {len(kordon)} Autobahnenden mit Zählstelle ({', '.join(s['name'] for s in kordon.values())}); "
      f"{len(durch)} Durchgangsfahrten ergänzt")

# --- 3. Lauf mit Durchgangsverkehr und Prüfung --------------------------------------------------------------------------
if len(durch):
    F2 = pd.concat([F, durch], ignore_index=True).sort_values('abfahrt_s').reset_index(drop=True)
    F2['id'] = np.arange(len(F2), dtype=np.int64)
else:
    F2 = F.copy()
F2 = F2.astype({'von': 'int64', 'nach': 'int64', 'abfahrt_s': 'int32', 'person': 'int64'})
s2, info2 = lauf(F2, V['durchlaeufe']) if len(durch) else (s1, info1)   # ohne Kordon ist Lauf 1 schon das Ergebnis
s2.to_parquet(tmp, index=False)
# Routen mit Fahrtmerkmalen (id = Zeile in F2)
ro = pd.read_parquet(ROUTEN)
F2[['id', 'person', 'art', 'abfahrt_s']].merge(ro, on='id').to_parquet(ROUTEN, index=False)
dtv = s2[[f'b{h}' for h in range(24)]].to_numpy().sum(1).astype(np.int64)
kordon_ids = {s['id'] for s in kordon.values()}
def median_paar(s):
    """Querschnitt des Zählabschnitts mit dem Median der Tageswerte (bei Kordonstellen der am Standort)."""
    if s['id'] in kordon_ids: return s['strecken']
    werte = np.array([dtv[p].sum() for p in s['abschnitt']])
    return s['abschnitt'][int(np.argsort(werte)[(len(werte) - 1) // 2])]


vergleich = []
for s in stellen:
    mp = median_paar(s)
    vergleich.append({'id': s['id'], 'name': s['name'], 'road': s['road'], 'gezaehlt_pkw': s['pkw'],
                      'simuliert': int(dtv[s['strecken']].sum()) if s['id'] in kordon_ids else int(np.median([dtv[p].sum() for p in s['abschnitt']])),
                      'kordon': s['id'] in kordon_ids, 'strecken': [int(i) for i in s['strecken']], 'median_strecken': [int(i) for i in mp],
                      'querschnitte': len(s['abschnitt'])})
pr = [v for v in vergleich if not v['kordon']]
g = np.array([v['gezaehlt_pkw'] for v in pr], float); m = np.array([v['simuliert'] for v in pr], float)
r2 = float(1 - ((g - m) ** 2).sum() / ((g - g.mean()) ** 2).sum()) if len(g) > 2 else None
korr = float(np.corrcoef(g, m)[0, 1]) if len(g) > 2 else None
mape = float(np.mean(np.abs(m - g) / g)) if len(g) else None
out = {'fahrten': int(len(F2)), 'durchgang': int(len(durch)), 'kordon': [s['name'] for s in kordon.values()],
       'pruefstellen': len(pr), 'r2': round(r2, 3) if r2 is not None else None, 'korrelation': round(korr, 3) if korr is not None else None,
       'mittlere_abweichung': round(mape, 3) if mape is not None else None, 'summe_simuliert_zu_gezaehlt': round(float(m.sum() / g.sum()), 3) if len(g) else None,
       'simulation': {k: info2[k] for k in ('angekommen', 'nicht_angekommen', 'durchgelassen', 'fahrzeug_km', 'fahrzeug_h', 'v_mittel_kmh', 'sekunden', 'durchlaeufe')},
       'vergleich': vergleich, 'stufe': 'L', 'hinweis': 'Pkw je Werktag (Kfz ohne Lkw; Lieferwagen bis 3,5 t im Wirtschaftsverkehr); simuliert = Median der Querschnitte entlang des Zählabschnitts; Kordonstellen sind Randbedingung, nicht Prüfung'}
json.dump(out, open(P.daten('verkehr_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"Prüfung an {len(pr)} Zählstellen ohne Anpassung: R² {out['r2']}, Korrelation {out['korrelation']}, mittlere Abweichung "
      f"{100 * (mape or 0):.0f} %, Summe simuliert/gezählt {out['summe_simuliert_zu_gezaehlt']}")
for v in sorted(vergleich, key=lambda v: -v['gezaehlt_pkw']):
    print(f"  {'K' if v['kordon'] else ' '} {v['name'][:32]:32} gezählt {v['gezaehlt_pkw']:6} simuliert {v['simuliert']:6}")
