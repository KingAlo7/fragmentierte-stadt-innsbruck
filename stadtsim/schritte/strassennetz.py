"""Straßennetz für die Verkehrssimulation: gerichtete Strecken zwischen Kreuzungen (OSM).

Aufruf: python -m stadtsim.schritte.strassennetz <stadt>
    -> daten/strassen_knoten.parquet   id, osm, lon, lat, rand, einfahrt, ausfahrt (offene Netzenden und Gebietsrand)
    -> daten/strassen_links.parquet    id, von, nach, laenge_m, v_kmh, kap_h, streifen, klasse, name, ref, lon, lat
                                        (Polylinie als Listen), gegenrichtung (id der Gegenrichtung oder -1)

Befahrbar sind die Klassen aus [verkehr.klassen]. Tempo: maxspeed, sonst Klassenwert; Kapazität: Wert je Fahrstreifen aus
verkehr.toml [verkehr_sim.kapazitaet_je_streifen] × Fahrstreifen (lanes je Richtung, sonst 1; Autobahn 2). Einbahnen nach oneway/junction=roundabout.
Geteilt wird an jedem Knoten, den mehrere Wege nutzen, und an Wegenden. Es bleibt das Netz, das (über die Außenzone an
den offenen Enden) in beide Richtungen zusammenhängt.
"""
import math
import numpy as np, pandas as pd
import osmium
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from stadtsim.profil import aus_argv

P = aus_argv()
K = {k: tuple(v) for k, v in P['verkehr']['klassen'].items()}
import tomllib
from pathlib import Path
_VS = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'verkehr.toml', 'rb'))['verkehr_sim']
KAP = _VS['kapazitaet_je_streifen']; RAND_KL = _VS['rand_klassen']
S, W, N, E = P.bbox
xy = P.proj.xy


def tempo(t, klasse):
    v = t.get('maxspeed', '')
    try:
        if v.endswith('mph'): return float(v[:-3]) * 1.609
        if v in ('walk',): return 7.0
        return float(v.split(';')[0]) if v and v[0].isdigit() else K[klasse][0]
    except ValueError:
        return K[klasse][0]


class H(osmium.SimpleHandler):
    def __init__(s):
        super().__init__(); s.wege = []; s.nutzung = {}

    def way(s, w):
        t = {k.k: k.v for k in w.tags}
        kl = t.get('highway')
        if kl not in K or t.get('access') in ('no', 'private') or t.get('motor_vehicle') == 'no' or t.get('area') == 'yes': return
        # Wege über den Rand des OSM-Auszugs: Knoten ohne Koordinate weglassen (sonst fiele der ganze Weg weg)
        pts = [(n.ref, n.location.lon, n.location.lat) for n in w.nodes if n.location.valid()]
        if len(pts) < 2: return
        if not any(S <= la <= N and W <= lo <= E for _, lo, la in pts): return
        s.wege.append((w.id, kl, t, pts))
        for r, _, _ in pts: s.nutzung[r] = s.nutzung.get(r, 0) + 1


h = H(); h.apply_file(str(P.osm_pbf), locations=True)
knoten_id, knoten = {}, []
links = []


def knoten_von(ref, lo, la):
    if ref not in knoten_id:
        knoten_id[ref] = len(knoten); knoten.append((ref, lo, la))
    return knoten_id[ref]


for wid, kl, t, pts in h.wege:
    ow = t.get('oneway', 'no'); rund = t.get('junction') in ('roundabout', 'circular')
    einbahn = ow in ('yes', '1', 'true', '-1') or rund or kl in ('motorway',) and ow != 'no'
    if ow == '-1': pts = pts[::-1]
    v = tempo(t, kl)
    try: streifen_ges = int(float(t.get('lanes', '0').split(';')[0]))
    except ValueError: streifen_ges = 0
    standard = 2 if kl in ('motorway', 'trunk') else 1
    streifen = max(1, streifen_ges if einbahn else streifen_ges // 2) if streifen_ges else standard
    # an Kreuzungen teilen
    teil = [pts[0]]
    for p in pts[1:]:
        teil.append(p)
        if p is pts[-1] or h.nutzung.get(p[0], 0) > 1:
            if len(teil) >= 2:
                a = knoten_von(*teil[0]); b = knoten_von(*teil[-1])
                if a != b:
                    lon = [q[1] for q in teil]; lat = [q[2] for q in teil]
                    x, y = xy(np.array(lon), np.array(lat))
                    laenge = float(np.hypot(np.diff(x), np.diff(y)).sum())
                    links.append((a, b, laenge, v, KAP.get(kl, K[kl][1]) * streifen, streifen, kl, t.get('name', ''), t.get('ref', ''), lon, lat, wid, not einbahn))
            teil = [p]

# gerichtete Strecken (zweiseitige Wege in beide Richtungen)
rows = []
for a, b, l, v, kap, st, kl, name, ref, lon, lat, wid, zwei in links:
    rows.append((a, b, l, v, kap, st, kl, name, ref, lon, lat, wid))
    if zwei: rows.append((b, a, l, v, kap, st, kl, name, ref, lon[::-1], lat[::-1], wid))
L = pd.DataFrame(rows, columns=['von', 'nach', 'laenge_m', 'v_kmh', 'kap_h', 'streifen', 'klasse', 'name', 'ref', 'lon', 'lat', 'osm_weg'])
# größte stark zusammenhängende Komponente. Offene Enden (nur Zu- oder nur Abfluss, z. B. Autobahnen, die den Auszug
# verlassen) sind über eine gedachte Außenzone verbunden: Sie bleiben im Netz und sind die Ein- und Ausfahrten.
n = len(knoten)
ein_grad = np.bincount(L['nach'], minlength=n); aus_grad = np.bincount(L['von'], minlength=n)
lon_k = np.array([k[1] for k in knoten]); lat_k = np.array([k[2] for k in knoten])
d = 0.002
am_rand = ~((lat_k > S + d) & (lat_k < N - d) & (lon_k > W + d) & (lon_k < E - d))
genutzt = (ein_grad + aus_grad) > 0
# Nur Knoten am Gebietsrand (bzw. außerhalb) sind offen: offene Enden mitten im Netz (Einbahn-Stummel, Kartierfehler)
# wären sonst Ein-/Ausfahrten des Außenverkehrs mitten in der Stadt; sie fallen mit der Komponentenbereinigung weg.
offen = genutzt & am_rand
senke = np.flatnonzero(offen & (ein_grad > 0)); quelle = np.flatnonzero(offen & (aus_grad > 0))
A = n   # Außenzone
zeilen = np.r_[L['von'].to_numpy(), senke, np.full(len(quelle), A)]
spalten = np.r_[L['nach'].to_numpy(), np.full(len(senke), A), quelle]
G = coo_matrix((np.ones(len(zeilen)), (zeilen, spalten)), shape=(n + 1, n + 1)).tocsr()
_, comp = connected_components(G, directed=True, connection='strong')
behalten = comp[:n] == comp[A]
L = L[behalten[L['von']] & behalten[L['nach']]].reset_index(drop=True)
alt = np.flatnonzero(behalten); neu = -np.ones(n, dtype=np.int64); neu[alt] = np.arange(len(alt))
L['von'] = neu[L['von']]; L['nach'] = neu[L['nach']]
Kn = pd.DataFrame([knoten[i] for i in alt], columns=['osm', 'lon', 'lat'])
Kn.insert(0, 'id', np.arange(len(Kn), dtype=np.int64))
# Rand: offene Enden und Knoten am Gebietsrand; einfahrt = von dort führt eine Strecke ins Netz, ausfahrt = umgekehrt
Kn['rand'] = offen[alt]
# Ein-/Ausfahrten des Außenverkehrs nur an Randknoten mit einer Straße der Klassen [verkehr_sim].rand_klassen (Anbindung
# äußerer Zonen an das Hauptnetz, wie in Verkehrsmodellen üblich); gibt es keine, alle Randknoten
haupt = np.zeros(len(Kn), bool)
h = L['klasse'].isin(RAND_KL).to_numpy(); haupt[L.loc[h, 'von']] = True; haupt[L.loc[h, 'nach']] = True
if not (Kn['rand'] & haupt).any(): haupt[:] = True
Kn['einfahrt'] = Kn['rand'] & haupt & (np.bincount(L['von'], minlength=len(Kn)) > 0)
Kn['ausfahrt'] = Kn['rand'] & haupt & (np.bincount(L['nach'], minlength=len(Kn)) > 0)
L.insert(0, 'id', np.arange(len(L), dtype=np.int64))
gegen = {(a, b, w): i for i, a, b, w in zip(L['id'], L['von'], L['nach'], L['osm_weg'])}
L['gegenrichtung'] = [gegen.get((b, a, w), -1) for a, b, w in zip(L['von'], L['nach'], L['osm_weg'])]
L = L.astype({'von': 'int64', 'nach': 'int64', 'streifen': 'int16', 'kap_h': 'float32', 'v_kmh': 'float32', 'laenge_m': 'float32'})
Kn.to_parquet(P.daten('strassen_knoten.parquet'), index=False)
L.drop(columns=['osm_weg']).to_parquet(P.daten('strassen_links.parquet'), compression='zstd', index=False)
print(f"{len(Kn)} Knoten ({int(Kn['rand'].sum())} am Rand), {len(L)} gerichtete Strecken, {L['laenge_m'].sum() / 2000:.0f} km Straße | "
      + ', '.join(f'{k} {v}' for k, v in L['klasse'].value_counts().head(6).items()))
