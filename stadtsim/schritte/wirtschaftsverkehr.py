"""Wirtschaftsverkehr mit Pkw und Lieferwagen bis 3,5 t: Touren der Betriebe (Dienstfahrten, Service, Lieferungen).

Aufruf: python -m stadtsim.schritte.wirtschaftsverkehr <stadt>   ->  daten/kfz_wirtschaft.parquet (wie kfz_fahrten, art wirtschaft)
                                                                          daten/wirtschaftsverkehr_pruefung.json

Tourenmodell nach dem Muster von WIVER (Sonntag 1996) mit Größenordnungen aus KiD 2010 (Stufe S/L, [wirtschaftsverkehr]
in vorgaben/verkehr.toml):
1. Fahrten je Arbeitsplatz und Tag nach Branche; daraus Touren je Betrieb (Fahrten / (Stopps + 1)).
2. Jede Tour beginnt und endet am Betrieb; Stopps bei anderen Betrieben (Anziehung = Arbeitsplätze) oder bei Haushalten
   (Anziehung = Einwohner), gewählt nach exp(-beta · km) vom vorigen Halt. Ein Teil der Stopps liegt im Umland
   (Umlandzone ∝ Einwohner · exp(-beta · km), Ein-/Ausfahrt nach stadtsim.anbindung).
3. Umgekehrt besuchen Betriebe des Umlands das Gebiet: so viele Halte wie Gebietstouren ins Umland führen (Spiegelung).
4. Beginn der Tour nach dem Tagesgang des Wirtschaftsverkehrs, Aufenthalt je Halt, Fahrzeit grob aus der Luftlinie.
Lkw über 3,5 t sind nicht enthalten (die Zählstellen weisen sie getrennt aus; verglichen wird mit Pkw).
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
W, U = _vt['wirtschaftsverkehr'], _vt['umland']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'wirtschaftsverkehr')])

K = pd.read_parquet(P.daten('strassen_knoten.parquet')); L = pd.read_parquet(P.daten('strassen_links.parquet'))
kx, ky = (np.asarray(a) for a in zu3035.transform(K['lon'].to_numpy(), K['lat'].to_numpy()))
lokal = L[~L['klasse'].isin(['motorway', 'motorway_link', 'trunk_link'])]
ok = np.zeros(len(K), bool); ok[lokal['von']] = True; ok[lokal['nach']] = True; ok &= ~K['rand'].to_numpy()
idx_ok = np.flatnonzero(ok); baum = cKDTree(np.column_stack([kx[idx_ok], ky[idx_ok]]))
A = Anbindung(K, L, kx, ky, _vt['anbindung'], rng)

b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['id', 'lon', 'lat', 'branche', 'arbeitsplaetze'])
b = b[b['arbeitsplaetze'] > 0].reset_index(drop=True)
bx, by = (np.asarray(a) for a in zu3035.transform(b['lon'].to_numpy(), b['lat'].to_numpy()))
b_knoten = idx_ok[baum.query(np.column_stack([bx, by]))[1]]
g = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat']).merge(
    pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'einwohner']), on='id')
g = g[g['einwohner'] > 0].reset_index(drop=True)
gx, gy = (np.asarray(a) for a in zu3035.transform(g['lon'].to_numpy(), g['lat'].to_numpy()))
g_knoten = idx_ok[baum.query(np.column_stack([gx, gy]))[1]]
Z = umland.zonen(P, U['radius_km'], U['zone_km'])
zgew = Z['ew'].to_numpy(float) * np.where(Z['land'].to_numpy() == P.cfg.get('land'), 1.0, U['grenze_faktor'])

# --- 1. Touren je Betrieb --------------------------------------------------------------------------------------------
rate = b['branche'].map(W['fahrten_je_ap']).fillna(W['fahrten_je_ap_sonst']).to_numpy()
stopps_mittel = W['stopps_je_tour']
touren = rng.poisson(rate * b['arbeitsplaetze'].to_numpy() / (stopps_mittel + 1))

# Tagesgang: Anteil der Tourbeginne je Stunde
gang = np.array(W['tagesgang'], float); gang /= gang.sum()

# Ziele im Gebiet: Betriebe (Arbeitsplätze) und Haushalte (Einwohner), gemeinsame Kandidatenliste
ziel_x = np.r_[bx, gx]; ziel_y = np.r_[by, gy]; ziel_k = np.r_[b_knoten, g_knoten]
ziel_w = np.r_[b['arbeitsplaetze'].to_numpy(float) * (1 - W['anteil_haushalte']) / b['arbeitsplaetze'].sum(),
               g['einwohner'].to_numpy(float) * W['anteil_haushalte'] / g['einwohner'].sum()]
# Ziele in 500-m-Zellen gesammelt (erst Zelle nach Gewicht und Entfernung, dann Ziel in der Zelle nach Gewicht)
zelle = pd.Series(list(zip((ziel_x // 500).astype(int), (ziel_y // 500).astype(int))))
codes, zell_id = np.unique(zelle.astype(str), return_inverse=True)
zw = np.bincount(zell_id, weights=ziel_w)
zcx = np.bincount(zell_id, weights=ziel_w * ziel_x) / zw; zcy = np.bincount(zell_id, weights=ziel_w * ziel_y) / zw
in_zelle = pd.Series(np.arange(len(zell_id))).groupby(zell_id).apply(np.array).to_dict()


def ziel_ziehen(x, y):
    """Nächster Halt im Gebiet ab (x, y): Zelle ∝ Gewicht · exp(-beta · km), darin Ziel ∝ Gewicht."""
    w = zw * np.exp(-W['beta_km'] * np.hypot(zcx - x, zcy - y) / 1000)
    c = rng.choice(len(zw), p=w / w.sum())
    j = in_zelle[c]
    return j[rng.choice(len(j), p=ziel_w[j] / ziel_w[j].sum())]


def zone_ziehen(x, y):
    d = np.hypot(Z['x'].to_numpy() - x, Z['y'].to_numpy() - y) / 1000
    w = zgew * np.exp(-W['beta_aussen_km'] * d)
    return rng.choice(len(Z), p=w / w.sum())


zeilen = []   # (von, nach, abfahrt_s)
n_aussen = 0
v_kmh = W['tempo_kmh']
for i in np.flatnonzero(touren):
    for _ in range(touren[i]):
        k = rng.geometric(1 / stopps_mittel) if stopps_mittel > 1 else 1
        t = (rng.choice(24, p=gang) * 3600 + rng.integers(0, 3600))
        x, y, knoten, aussen = bx[i], by[i], b_knoten[i], False
        for _s in range(max(k, 1)):
            if len(Z) and rng.random() < W['anteil_umland']:
                z = zone_ziehen(bx[i], by[i]); n_aussen += 1
                zx, zy = Z['x'].iat[z], Z['y'].iat[z]
                if not aussen:   # vom Gebiet ins Umland
                    nk = A.ausfahrt(np.array([knoten]), np.array([zx]), np.array([zy]))[0]
                    zeilen.append((knoten, nk, t)); t += int(np.hypot(zx - x, zy - y) * 1.3 / (v_kmh / 3.6))
                x, y, aussen = zx, zy, True
            else:
                j = ziel_ziehen(x, y)
                if aussen:   # zurück ins Gebiet
                    ek = A.einfahrt(np.array([ziel_k[j]]), np.array([x]), np.array([y]))[0]
                    zeilen.append((ek, ziel_k[j], t))
                else:
                    zeilen.append((knoten, ziel_k[j], t))
                t += int(np.hypot(ziel_x[j] - x, ziel_y[j] - y) * 1.3 / (v_kmh / 3.6))
                x, y, knoten, aussen = ziel_x[j], ziel_y[j], ziel_k[j], False
            t += int(rng.exponential(W['aufenthalt_min'] * 60))
        # Rückfahrt zum Betrieb
        if aussen:
            zeilen.append((A.einfahrt(np.array([b_knoten[i]]), np.array([x]), np.array([y]))[0], b_knoten[i], t))
        else:
            zeilen.append((knoten, b_knoten[i], t))

# --- 3. Spiegelung: Betriebe des Umlands besuchen das Gebiet (je ein Hin- und Rückweg) -------------------------------
n_rein = int(round(n_aussen * W['spiegel_faktor']))
for _ in range(n_rein):
    z = rng.choice(len(Z), p=zgew / zgew.sum()) if len(Z) else None
    if z is None: break
    zx, zy = Z['x'].iat[z], Z['y'].iat[z]
    j = ziel_ziehen(zx, zy)
    t = rng.choice(24, p=gang) * 3600 + rng.integers(0, 3600) + int(np.hypot(ziel_x[j] - zx, ziel_y[j] - zy) / (v_kmh / 3.6))
    ek = A.einfahrt(np.array([ziel_k[j]]), np.array([zx]), np.array([zy]))[0]
    ak = A.ausfahrt(np.array([ziel_k[j]]), np.array([zx]), np.array([zy]))[0]
    zeilen.append((ek, ziel_k[j], t)); zeilen.append((ziel_k[j], ak, t + int(rng.exponential(W['aufenthalt_min'] * 60))))

f = pd.DataFrame(zeilen, columns=['von', 'nach', 'abfahrt_s'])
f = f[f['von'] != f['nach']].reset_index(drop=True)
f['abfahrt_s'] = f['abfahrt_s'].clip(upper=26 * 3600).astype(np.int32)
f.insert(0, 'person', np.int64(-3)); f['art'] = 'wirtschaft'
f = f.astype({'von': 'int64', 'nach': 'int64'})
f.to_parquet(P.daten('kfz_wirtschaft.parquet'), index=False)
pr = {'touren': int(touren.sum()), 'fahrten': int(len(f)), 'halte_umland': n_aussen, 'besuche_aus_umland': n_rein,
      'fahrten_je_arbeitsplatz': round(len(f) / b['arbeitsplaetze'].sum(), 3), 'stufe': 'S/L'}
json.dump(pr, open(P.daten('wirtschaftsverkehr_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"Wirtschaftsverkehr: {pr['touren']} Touren, {pr['fahrten']} Fahrten ({pr['fahrten_je_arbeitsplatz']} je Arbeitsplatz), "
      f"{n_aussen} Halte im Umland, {n_rein} Besuche aus dem Umland")
