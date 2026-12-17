"""Wohnungsmarkt (Phase F, Teil 1): Wohnungen, Bauperiode, Rechtsverhältnis, Mieten, Kaufpreise und Bodenwert.

Aufruf: python -m stadtsim.schritte.wohnungsmarkt <stadt>
    -> daten/wohnungen.parquet       je Wohnung: id, gebaeude, flaeche_m2, haushalt (-1 = leer), rechtsverhaeltnis,
                                     mietdauer (Jahre, nur Mieter), miete_m2 (bezahlte Nettomiete), marktmiete_m2 (Neuvertrag),
                                     preis_m2 (Verkehrswert je m² Wohnfläche)
    -> daten/gebaeude_markt.parquet  je Wohngebäude: id, gemeinde, baujahr, bauperiode_quelle, eigentuemer (privat | gemeinde |
                                     genossenschaft), lage (Lagefaktor), jobs_30, versorgung, gruen, laerm_db, bodenwert_m2
    -> daten/wohnungsmarkt.json      Kennzahlen und Prüfung

1. Wohnungen je Gebäude aus der Wohnungsschätzung (Phase B); Wohnfläche = Wohn-BGF × Nutzflächenanteil, lognormal auf die
   Wohnungen verteilt; Haushalte nach Größe auf die Wohnungen (größter Haushalt in die größte Wohnung), Rest leer.
2. Bauperiode: OSM-Jahreszahlen, sonst Verteilung je Gemeinde (AT: Mikrozensus je Bundesland und Gemeindegröße, B;
   DE: Zensus-Gitter, A), zugeteilt nach Abstand zu alten Gebäuden (S).
3. Rechtsverhältnis: AT nach Mikrozensus (Gebäudegröße, Bundesland, Gemeindegröße, Haushaltsgröße; Gemeinde- und
   Genossenschaftswohnungen in ganzen Häusern nach Bauperiode), DE nach der Eigentümerquote im Gitter.
4. Lage: Erreichbarkeit von Arbeitsplätzen, Versorgung zu Fuß, Freiraum im Umkreis (nicht Siedlungsfläche der
   Landnutzung), Straßenlärm aus der Verkehrssimulation (Linienquellen, alle simulierten Straßen).
5. Mieten (AT: Mikrozensus, DE: Zensus-Gitter) und Kaufpreise (AT: Immobilien-Durchschnittspreise je Bezirk) mit dem
   Lagefaktor; das amtliche Niveau je Bezirk bzw. Gemeinde bleibt erhalten.
6. Bodenwert: Verkehrswert minus Gebäudewert je m² Grund, über die Nachbarschaft ausgebreitet; Prüfung (AT) gegen die
   Baugrundpreise je Gemeinde, die nicht in das Modell eingehen.
"""
import json, re, tomllib
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd, shapely
from scipy import ndimage
from scipy.spatial import cKDTree
from scipy.stats import spearmanr
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
CODE = Path(__file__).resolve().parent.parent
V = tomllib.load(open(CODE / 'vorgaben' / 'wohnungsmarkt.toml', 'rb'))
GV = tomllib.load(open(CODE / 'vorgaben' / 'gebaeude.toml', 'rb'))
AT = P.cfg.get('land') == 'AT'
NAT = STAEDTE / '_national' / ('AT' if AT else 'DE')
rng = np.random.default_rng(V['seed'])
JAHR = 2025

# --- Gebäude, Gemeinden ------------------------------------------------------------------------------------------------------
g = gpd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat', 'flaeche_m2', 'geschosse', 'bgf_m2', 'geometry'])
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'wohn_bgf_m2', 'wohnungen'])
g = g.merge(gw, on='id', how='left').fillna({'wohn_bgf_m2': 0, 'wohnungen': 0})
gm = g.to_crs(P.proj.epsg)
pt = gm.geometry.representative_point()
X, Y = pt.x.to_numpy(), pt.y.to_numpy()
hh = pd.read_parquet(P.daten('haushalte.parquet'), columns=['id', 'gemeinde', 'gebaeude', 'typ', 'groesse'])
hh = hh[hh['typ'] != 'anstalt']                       # Heime: kein Wohnungsmarkt
pos = pd.Series(np.arange(len(g)), index=g['id'])
hh['gi'] = pos.reindex(hh['gebaeude']).to_numpy()
hh = hh.dropna(subset=['gi']); hh['gi'] = hh['gi'].astype(int)

bnd = [f for f in P.json('daten', 'boundaries.geojson')['features'] if f['properties'].get('kind') == 'gemeinde']
bg = gpd.GeoDataFrame({'gemeinde': [f['properties']['name'] for f in bnd]},
                      geometry=[shapely.geometry.shape(f['geometry']) for f in bnd], crs=4326).to_crs(P.proj.epsg)
j = gpd.sjoin(gpd.GeoDataFrame({'gi': np.arange(len(g))}, geometry=pt, crs=gm.crs), bg, predicate='within')
gemeinde = np.full(len(g), '', dtype=object)
gemeinde[j['gi'].to_numpy()] = j['gemeinde'].to_numpy()
# Gebäude mit Haushalten: Gemeinde der Haushalte (Synthese), sonst die Grenze
hg = hh.groupby('gi')['gemeinde'].first()
gemeinde[hg.index.to_numpy()] = hg.to_numpy()
stat = P.json('daten', 'gemeinden_statistik.json') if P.daten('gemeinden_statistik.json').exists() else {}
gkz = {n: str(v.get('gkz') or '') for n, v in stat.items()}
bev = {n: v.get('bev') or 0 for n, v in stat.items()}


def groessenklasse(n):
    b = bev.get(n, 0)
    return 'andere Gemeinden > 100 000 Einw.' if b > 100000 else 'Gemeinden > 10 000 u. ≤ 100 000 Einw.' if b > 10000 else 'Gemeinden ≤ 10 000 Einw.'


BUNDESLAND = {'1': 'Burgenland', '2': 'Kärnten', '3': 'Niederösterreich', '4': 'Oberösterreich', '5': 'Salzburg', '6': 'Steiermark',
              '7': 'Tirol', '8': 'Vorarlberg', '9': 'Wien'}
bl_stadt = BUNDESLAND.get(str(P.cfg.get('region', '')).split('-')[-1], 'Tirol') if AT else None
bundesland = lambda n: BUNDESLAND.get(gkz.get(n, '')[:1], bl_stadt) if AT else None

# --- 1. Wohnungen ------------------------------------------------------------------------------------------------------------
n_hh = np.bincount(hh['gi'], minlength=len(g))
n_whg = np.maximum(g['wohnungen'].to_numpy().astype(int), n_hh)
wohn = np.flatnonzero(n_whg > 0)
w_geb = np.repeat(wohn, n_whg[wohn])
gesamt = np.maximum(g['wohn_bgf_m2'].to_numpy()[wohn] * V['nutzflaeche_anteil'], n_whg[wohn] * V['flaeche_min'])
gewicht = rng.lognormal(0, V['streuung_flaeche'], len(w_geb))
summe = np.bincount(np.repeat(np.arange(len(wohn)), n_whg[wohn]), weights=gewicht)
flaeche = gewicht / np.repeat(summe, n_whg[wohn]) * np.repeat(gesamt, n_whg[wohn])
flaeche = np.clip(flaeche, V['flaeche_min'], V['flaeche_max'])
W = pd.DataFrame({'id': np.arange(len(w_geb)), 'gi': w_geb, 'flaeche_m2': flaeche.round(1)})
# Haushalte -> Wohnungen: innerhalb des Gebäudes nach Größe sortiert paaren
W['rang'] = W.sort_values(['gi', 'flaeche_m2'], ascending=[True, False]).groupby('gi').cumcount()
hh['rang'] = hh.sort_values(['gi', 'groesse'], ascending=[True, False]).groupby('gi').cumcount()
W = W.merge(hh[['gi', 'rang', 'id', 'groesse']].rename(columns={'id': 'haushalt'}), on=['gi', 'rang'], how='left')
W['haushalt'] = W['haushalt'].fillna(-1).astype(np.int64)
W['groesse'] = W['groesse'].fillna(0).astype(int)
klein = n_whg <= 2                                    # Gebäude mit 1–2 Wohnungen (Häuser)
W['klein'] = klein[W['gi']]
W['gemeinde'] = gemeinde[W['gi']]

# --- 2. Bauperiode -----------------------------------------------------------------------------------------------------------
# OSM-Jahreszahlen und historische Merkmale (Punkte im Grundriss)
jahr_osm = np.full(len(g), -1)
alt_xy = []
for e in P.json('roh', 'osm', 'bld.json')['elements']:
    t = e.get('tags', {})
    jt = next((t[k] for k in ('start_date', 'building:year', 'construction_date', 'year_of_construction') if k in t), None)
    hist = 'historic' in t or 'heritage' in t
    if jt is None and not hist: continue
    m = re.search(r'(1[0-9]{3}|20[0-2][0-9])', str(jt or ''))
    jr = int(m.group(1)) if m else (V['bauperiode']['historisch_bis'] if hist else None)
    if jr is None: continue
    if 'lat' in e: lo, la = e['lon'], e['lat']
    elif e.get('geometry'): lo, la = np.mean([p['lon'] for p in e['geometry']]), np.mean([p['lat'] for p in e['geometry']])
    else: continue
    alt_xy.append((lo, la, jr))
if alt_xy:
    a = np.array(alt_xy)
    ap = gpd.GeoDataFrame({'jahr': a[:, 2].astype(int)}, geometry=gpd.points_from_xy(a[:, 0], a[:, 1]), crs=4326).to_crs(gm.crs)
    ja = gpd.sjoin(ap, gm[['geometry']].reset_index(names='gi'), predicate='within').drop_duplicates('gi')
    jahr_osm[ja['gi'].to_numpy()] = ja['jahr'].to_numpy()
    kern = np.column_stack([ap.geometry.x, ap.geometry.y])[a[:, 2] < 1920]
else:
    kern = np.empty((0, 2))
# Ordnung: Abstand zum nächsten alten Gebäude (historische Kerne, auch der Dörfer), mit Zufall
abstand = cKDTree(kern).query(np.column_stack([X, Y]))[0] if len(kern) else rng.random(len(g))
a_rang = pd.Series(abstand).rank(pct=True).to_numpy()
ordnung = (1 - V['bauperiode']['streuung_rang']) * a_rang + V['bauperiode']['streuung_rang'] * rng.random(len(g))

baujahr = np.full(len(g), -1)
quelle_bj = np.full(len(g), '', dtype=object)
fest = (jahr_osm > 0) & (n_whg > 0)
baujahr[fest] = jahr_osm[fest]; quelle_bj[fest] = 'osm'


def zuteilen(idx, anteile, grenzen_von, grenzen_bis):
    """Gebäude idx (nach ordnung) den Perioden zuteilen, gewichtet mit ihren Wohnungen; Jahr gleichverteilt in der Periode."""
    idx = idx[np.argsort(ordnung[idx])]
    w = n_whg[idx].astype(float); ziel = np.cumsum(anteile / anteile.sum()) * w.sum()
    k = np.searchsorted(ziel, np.cumsum(w) - w / 2).clip(0, len(anteile) - 1)
    baujahr[idx] = rng.integers(grenzen_von[k], grenzen_bis[k])
    return k


if AT:
    bp = pd.read_parquet(NAT / 'bauperiode.parquet').set_index('merkmal')
    sp = [c for c in bp.columns if c.startswith(('vor_', 'a1', 'a2'))]
    bis = np.array(V['bauperiode']['grenzen']); von = np.r_[1850, bis[:-1]]
    for n in sorted(set(gemeinde[wohn])):
        anteil = bp.loc[bundesland(n), sp].to_numpy(float) * bp.loc[groessenklasse(n), sp].to_numpy(float) / bp.loc['Insgesamt', sp].to_numpy(float)
        idx = np.flatnonzero((gemeinde == n) & (n_whg > 0) & ~fest)
        if len(idx): zuteilen(idx, anteil, von, bis); quelle_bj[idx] = 'mikrozensus'
else:
    gb = pd.read_parquet(NAT / 'gitter_baujahr.parquet')
    sp = ['vor_1919', 'a1919_bis_1948', 'a1949_bis_1978', 'a1979_bis_1990', 'a1991_bis_2000', 'a2001_bis_2013', 'a2014_bis_2019', 'a2020_und_spaeter']
    bis = np.array([1919, 1949, 1979, 1991, 2001, 2014, 2020, 2026]); von = np.r_[1850, bis[:-1]]
    from pyproj import Transformer
    lx, ly = Transformer.from_crs(4326, 3035, always_xy=True).transform(g['lon'].to_numpy(), g['lat'].to_numpy())
    zelle = (np.floor(ly / 100).astype(np.int64) * 100) * 10_000_000 + np.floor(lx / 100).astype(np.int64) * 100
    gb['zelle'] = gb['n'].astype(np.int64) * 10_000_000 + gb['e'].astype(np.int64)
    gb = gb[gb['zelle'].isin(set(zelle[wohn]))].set_index('zelle')
    gesamt_ant = gb[sp].fillna(0).sum().to_numpy(float)
    offen = (n_whg > 0) & ~fest
    for z, idx in pd.Series(np.flatnonzero(offen)).groupby(zelle[offen]):
        anteil = gb.loc[z, sp].fillna(0).to_numpy(float) if z in gb.index else np.zeros(len(sp))
        if anteil.sum() <= 0: anteil = gesamt_ant
        zuteilen(idx.to_numpy(), anteil, von, bis)
        quelle_bj[idx.to_numpy()] = 'zensus' if z in gb.index else 'zensus_gemeinde'

# --- 3. Rechtsverhältnis -----------------------------------------------------------------------------------------------------
eigentuemer = np.full(len(g), 'privat', dtype=object)
W['rv'] = ''
if AT:
    r12 = pd.read_parquet(NAT / 'rechtsverhaeltnis_1_2_whg.parquet').set_index('merkmal')
    r3 = pd.read_parquet(NAT / 'rechtsverhaeltnis_3_whg.parquet').set_index('merkmal')
    rg = pd.read_parquet(NAT / 'rechtsverhaeltnis.parquet')
    rbp = rg[rg['gruppe'] == 'Bauperiode'].set_index('merkmal')
    # Neigung je Bauperiode (AT-Perioden in Reihenfolge) für Gemeinde- und Genossenschaftshäuser
    neig = {t: (rbp[t] / rg.set_index('merkmal').loc['Insgesamt', t]).to_numpy(float) for t in ('gemeinde', 'genossenschaft')}
    p_idx = np.searchsorted(np.array(V['bauperiode']['grenzen']), baujahr, side='right').clip(0, len(neig['gemeinde']) - 1)
    rgr = rg[rg['gruppe'] == 'Haushaltsgröße'].set_index('merkmal')
    ins = rg.set_index('merkmal').loc['Insgesamt']
    def groessenfaktor(spalte):
        f = (rgr[spalte] / ins[spalte]).to_numpy(float)
        return lambda k: f[np.clip(k, 1, 5) - 1]
    f_eig = lambda k: (groessenfaktor('hauseigentum')(k) * ins['hauseigentum'] + groessenfaktor('wohnungseigentum')(k) * ins['wohnungseigentum']) / (ins['hauseigentum'] + ins['wohnungseigentum'])
    f_miete, f_sonst = groessenfaktor('andere_hauptmiete'), groessenfaktor('sonstige')

    def ohne_wien(tab, spalten):
        """Österreich ohne Wien: Wien prägt die Gesamtzahl (viele Gemeindewohnungen), ist aber eine eigene Größenklasse."""
        n, nw = tab.loc['Insgesamt', 'insgesamt_1000'], tab.loc['Wien', 'insgesamt_1000']
        if isinstance(nw, pd.Series): nw = nw.iloc[0]
        w = tab.loc['Wien', spalten]; w = w.iloc[0] if isinstance(w, pd.DataFrame) else w
        return (tab.loc['Insgesamt', spalten].to_numpy(float) * n - w.to_numpy(float) * nw) / (n - nw)

    def anteile(tab, n, spalten):
        a = tab.loc[bundesland(n), spalten].to_numpy(float)
        if isinstance(tab.loc[bundesland(n), spalten], pd.DataFrame): a = tab.loc[bundesland(n), spalten].iloc[-1].to_numpy(float)
        if V['rechtsverhaeltnis']['staedtischer_zuschlag']:
            a = a * tab.loc[groessenklasse(n), spalten].to_numpy(float) / ohne_wien(tab, spalten)
        return a / a.sum()

    def haushalte_waehlen(sel, ziel, namen, faktoren):
        """Rechtsverhältnis je bewohnter Wohnung: Grundanteile × Faktor nach Haushaltsgröße, auf die Zielanteile skaliert."""
        if not sel.any(): return
        k = W.loc[sel, 'groesse'].to_numpy()
        m = np.column_stack([f(k) for f in faktoren]); s = np.ones(len(namen))
        for _ in range(20):
            p = m * s; p /= p.sum(1, keepdims=True); s *= ziel / np.maximum(p.mean(0), 1e-9)
        u = rng.random(len(k))[:, None]
        W.loc[sel, 'rv'] = np.array(namen)[(u > np.cumsum(p, 1)).sum(1)]

    for n in sorted(set(gemeinde[wohn])):
        in_g = W['gemeinde'] == n; bewohnt = W['haushalt'] >= 0
        # Häuser mit 1–2 Wohnungen
        a12 = anteile(r12, n, ['eigentum', 'hauptmiete', 'sonstige'])
        haushalte_waehlen(in_g & bewohnt & W['klein'], a12, ['hauseigentum', 'miete', 'sonstige'], [f_eig, f_miete, f_sonst])
        # Häuser mit 3+ Wohnungen: zuerst Gemeinde- und Genossenschaftshäuser
        a3 = anteile(r3, n, ['eigentum', 'gemeinde', 'genossenschaft', 'andere_hauptmiete', 'sonstige'])
        geb = np.flatnonzero((gemeinde == n) & (n_whg > 2))
        frei = np.ones(len(geb), bool); bewohnte = np.bincount(W.loc[in_g & bewohnt, 'gi'], minlength=len(g))[geb]
        for t, ant in (('gemeinde', a3[1]), ('genossenschaft', a3[2])):
            ziel = ant * bewohnte.sum()
            if ziel <= 0 or not frei.any(): continue
            gew = np.where(frei, bewohnte * neig[t][p_idx[geb]], 0) + 1e-12
            reihe = rng.choice(len(geb), size=int(frei.sum()), replace=False, p=gew / gew.sum())
            stop = np.searchsorted(np.cumsum(bewohnte[reihe]), ziel) + 1
            eigentuemer[geb[reihe[:stop]]] = t; frei[reihe[:stop]] = False
        oeff = np.isin(W['gi'], geb[~frei])
        W.loc[in_g & bewohnt & oeff, 'rv'] = eigentuemer[W.loc[in_g & bewohnt & oeff, 'gi']]
        rest = np.array([a3[0], a3[3], a3[4]]); rest /= rest.sum()
        haushalte_waehlen(in_g & bewohnt & ~W['klein'] & ~oeff, rest, ['wohnungseigentum', 'miete', 'sonstige'], [f_eig, f_miete, f_sonst])
else:
    ge = pd.read_parquet(NAT / 'gitter_eigentum.parquet')
    ge['zelle'] = ge['n'].astype(np.int64) * 10_000_000 + ge['e'].astype(np.int64)
    q = ge.set_index('zelle')['quote'].reindex(pd.Index(zelle)).to_numpy() / 100
    W['q'] = q[W['gi']]
    for n in sorted(set(gemeinde[wohn])):
        sel = (W['gemeinde'] == n) & (W['haushalt'] >= 0)
        W.loc[sel & W['q'].isna(), 'q'] = np.nanmean(W.loc[sel, 'q']) if W.loc[sel, 'q'].notna().any() else 0.45
    bew = W[W['haushalt'] >= 0]
    # in der Zelle die Haushalte mit dem höchsten Rang Eigentümer (Häuser, größere Haushalte), Anteil = Eigentümerquote
    rang = bew['klein'] * 2 + np.minimum(bew['groesse'], 4) / 4 + rng.random(len(bew))
    zz = zelle[bew['gi']]
    pr = pd.Series(rang.to_numpy()).groupby(zz).rank(ascending=False, pct=True).to_numpy()
    eig = pr <= bew['q'].to_numpy()
    W.loc[bew.index, 'rv'] = np.where(eig, np.where(bew['klein'], 'hauseigentum', 'wohnungseigentum'), 'miete')
    W = W.drop(columns='q')

# Mietdauer (Jahre) der Mieter: Verteilung nach Mikrozensus (AT, Bundesland; DE: Tirol als Näherung, ausgewiesen)
mz = pd.read_parquet(STAEDTE / '_national' / 'AT' / 'mieten.parquet')
mz_bl = mz[mz['bundesland'] == (bl_stadt or 'Tirol')]
dauer = mz_bl[mz_bl['gruppe'] == 'Mietvertragsdauer']
klassen = np.array(V['miete']['dauer_klassen'], float)
mieter = W['rv'].isin(['miete', 'gemeinde', 'genossenschaft']).to_numpy()
k = rng.choice(len(dauer), size=int(mieter.sum()), p=(dauer['wohnungen_1000'] / dauer['wohnungen_1000'].sum()).to_numpy())
W['mietdauer'] = np.nan
W.loc[mieter, 'mietdauer'] = (klassen[k, 0] + rng.random(len(k)) * (klassen[k, 1] - klassen[k, 0])).round(1)

# --- 4. Lage -----------------------------------------------------------------------------------------------------------------
L = V['lage']
rz = np.load(P.daten('reisezeiten.npz'))
zellen = rz['zellen']
zbaum = cKDTree(np.column_stack(P.proj.xy(zellen[:, 2], zellen[:, 3])))
z_geb = zbaum.query(np.column_stack([X, Y]))[1]
b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['typ', 'lon', 'lat', 'arbeitsplaetze'])
bx, by = P.proj.xy(b['lon'].to_numpy(), b['lat'].to_numpy())
z_b = zbaum.query(np.column_stack([bx, by]))[1]
nz = len(zellen)
jobs_z = np.bincount(z_b, weights=b['arbeitsplaetze'].to_numpy(float), minlength=nz)
kat = b['typ'].map({t: v[0] for t, v in GV['kategorien'].items()})
vers_z = np.bincount(z_b[kat.isin(L['versorgung']).to_numpy()], minlength=nz).astype(float)
modus = 'oev' if 'oev' in rz.files else 'rad'
mob = tomllib.load(open(CODE / 'vorgaben' / 'mobilitaet.toml', 'rb'))['verkehrsmittel']['binnen_min']
M = rz[modus].astype(float); np.fill_diagonal(M, mob.get(modus, 5))
Mf = rz['fuss'].astype(float); np.fill_diagonal(Mf, mob.get('fuss', 5))
jobs_30 = ((M <= L['arbeitsplaetze_min']) * jobs_z[None, :]).sum(1)
versorgung = ((Mf <= L['versorgung_min']) * vers_z[None, :]).sum(1)

# Grün: Freiraum = nicht Siedlungsfläche der Landnutzung (tiris-Realnutzung bzw. OSM), Grünanlagen zählen als frei
RZ = 25
x0, y0 = X.min() - 1000, Y.min() - 1000
nx, ny = int((X.max() + 1000 - x0) / RZ) + 1, int((Y.max() + 1000 - y0) / RZ) + 1
ln_f = P.json('roh', 'norm', 'landnutzung.geojson')['features']
sied = [shapely.geometry.shape(f['geometry']) for f in ln_f if f['properties'].get('kat') not in L['gruen_kategorien']]
gruen_r = np.ones((ny, nx), np.float32)
if sied:
    gs = gpd.GeoSeries([shapely.make_valid(x) for x in sied], crs=4326).to_crs(gm.crs)
    gx, gy = np.meshgrid(x0 + (np.arange(nx) + 0.5) * RZ, y0 + (np.arange(ny) + 0.5) * RZ)
    treffer = shapely.STRtree(gs.values).query(shapely.points(gx.ravel(), gy.ravel()), predicate='within')
    gruen_r.ravel()[np.unique(treffer[0])] = 0
r = int(L['gruen_radius_m'] / RZ)
kern_k = (np.add.outer(np.arange(-r, r + 1) ** 2, np.arange(-r, r + 1) ** 2) <= r * r).astype(np.float32)
gruen_r = ndimage.convolve(gruen_r, kern_k / kern_k.sum(), mode='constant')
ix = ((X - x0) / RZ).astype(int).clip(0, nx - 1); iy = ((Y - y0) / RZ).astype(int).clip(0, ny - 1)
gruen = gruen_r[iy, ix]

# Lärm: Kfz je Tag der simulierten Strecken im Umkreis
laerm = np.zeros(len(g))
if P.daten('verkehr_sim.parquet').exists():
    vs = pd.read_parquet(P.daten('verkehr_sim.parquet'))
    dtv = vs[[f'b{h}' for h in range(24)]].sum(axis=1).to_numpy(float)
    sl = pd.read_parquet(P.daten('strassen_links.parquet'), columns=['id', 'lon', 'lat']).set_index('id').reindex(vs['id'])
    ok = dtv > 0
    linien = [shapely.LineString(np.column_stack(P.proj.xy(np.asarray(lo), np.asarray(la)))) for lo, la in zip(sl['lon'][ok], sl['lat'][ok])]
    baum = shapely.STRtree(linien)
    gp = shapely.points(X[wohn], Y[wohn])
    a_i, l_i = baum.query(gp, predicate='dwithin', distance=L['laerm_radius_m'])
    d = shapely.distance(gp[a_i], np.array(linien)[l_i])
    # Linienquelle: Intensität ∝ Kfz/Abstand, je Abschnitt nur der Anteil des Sichtwinkels (θ/π), sonst zählt eine
    # Straße so oft, wie sie in Abschnitte geteilt ist
    anf = np.array([l.coords[0] for l in linien]); end = np.array([l.coords[-1] for l in linien])
    px, py = X[wohn][a_i], Y[wohn][a_i]
    w1 = np.arctan2(anf[l_i, 1] - py, anf[l_i, 0] - px); w2 = np.arctan2(end[l_i, 1] - py, end[l_i, 0] - px)
    theta = np.abs((w1 - w2 + np.pi) % (2 * np.pi) - np.pi)
    energie = np.bincount(a_i, weights=dtv[ok][l_i] * 10 / np.maximum(d, 10) * theta / np.pi, minlength=len(wohn))
    laerm[wohn] = np.where(energie > 0, 10 * np.log10(np.maximum(energie, 1e-9)) + L['laerm_konstante'], 0)

lage_ln = (L['e_arbeitsplaetze'] * np.log1p(jobs_30[z_geb]) + L['e_versorgung'] * np.log1p(versorgung[z_geb])
           + L['b_gruen'] * gruen + L['b_laerm'] * np.maximum(laerm - L['laerm_schwelle_db'], 0))

# --- 5. Mieten und Preise ----------------------------------------------------------------------------------------------------
W['baujahr'] = baujahr[W['gi']]
W['lage_ln'] = lage_ln[W['gi']]
if AT:
    bezirk = np.array([gkz.get(n, '')[:3] if len(gkz.get(n, '')) == 5 else '' for n in gemeinde], dtype=object)
    W['bezirk'] = bezirk[W['gi']]
    # Gemeinden jenseits der Staatsgrenze (z. B. Bayern im Salzburger Gebiet): Werte des häufigsten Bezirks übertragen (C)
    uebertragen = W['bezirk'] == ''
    if uebertragen.any(): W.loc[uebertragen, 'bezirk'] = W.loc[~uebertragen, 'bezirk'].mode().iloc[0]
    # Lage je Bezirk auf Mittel 0 (Niveau bleibt amtlich)
    W['lage_rel'] = W['lage_ln'] - W.groupby('bezirk')['lage_ln'].transform('mean')
    mi = mz_bl.set_index(['gruppe', 'merkmal'])['miete_m2']
    ins = mi[('Insgesamt', 'Insgesamt')]
    per_namen = ['vor 1919', '1919 bis 1944', '1945 bis 1960', '1961 bis 1970', '1971 bis 1980', '1981 bis 1990', '1991 bis 2000',
                 '2001 bis 2010', '2011 und später']
    f_per = np.array([mi[('Bauperiode', p)] / ins for p in per_namen])
    pi = np.searchsorted(np.array(V['bauperiode']['grenzen']), W['baujahr'], side='right').clip(0, 8)
    f_gk = np.array([mi.get(('Gemeindegrößenklasse', groessenklasse(n)), ins) / ins for n in W['gemeinde']])
    dk = dauer.reset_index(drop=True)
    f_dauer_k = (dk['miete_m2'] / ins).to_numpy()
    dkl = np.searchsorted(klassen[:, 1], W['mietdauer'].fillna(0), side='right').clip(0, len(dk) - 1)
    basis = {'miete': mi[('Rechtsverhältnis', 'andere Hauptmiete')], 'gemeinde': mi[('Rechtsverhältnis', 'Gemeindewohnung')],
             'genossenschaft': mi[('Rechtsverhältnis', 'Genossenschaftswohnung')]}
    a = V['miete']['lage_anteil']
    W['marktmiete_m2'] = basis['miete'] * f_per[pi] * f_gk * f_dauer_k[0] * np.exp(a * W['lage_rel'])
    bez = W['rv'].map(basis).to_numpy(float)
    W['miete_m2'] = np.where(W['rv'] == 'miete', basis['miete'] * f_per[pi] * f_gk * f_dauer_k[dkl] * np.exp(a * W['lage_rel']),
                             np.where(W['rv'].isin(['gemeinde', 'genossenschaft']), bez * np.exp(0.3 * a * W['lage_rel']), np.nan))
    # Kaufpreise: Wohnungen (3+) bzw. Häuser (1–2), Klasse nach Bauperiode und Wohnfläche
    iw = pd.read_parquet(NAT / 'immo_wohnungen.parquet'); ih = pd.read_parquet(NAT / 'immo_haeuser.parquet')
    iw = iw.groupby(['bezirk', 'baujahr_von', 'flaeche_von'], dropna=False)['eur_m2'].apply(lambda v: float(np.exp(np.log(v).mean()))).reset_index()
    ih = ih[ih['variante'] == 'B']
    def preisbasis(tab, sel):
        t = tab[tab['bezirk'].isin(set(W.loc[sel, 'bezirk']))]
        out = np.full(int(sel.sum()), np.nan)
        for bz, d in t.groupby('bezirk'):
            s = (W.loc[sel, 'bezirk'] == bz).to_numpy()
            if not s.any(): continue
            pv = np.sort(d['baujahr_von'].fillna(0).unique()); fv = np.sort(d['flaeche_von'].unique())
            bj = W.loc[sel, 'baujahr'].to_numpy()[s]; fl = W.loc[sel, 'flaeche_m2'].to_numpy()[s]
            kp = pv[np.searchsorted(pv, bj, side='right') - 1]; kf = fv[np.searchsorted(fv, fl, side='right') - 1]
            nach = d.assign(baujahr_von=d['baujahr_von'].fillna(0)).set_index(['baujahr_von', 'flaeche_von'])['eur_m2']
            out[s] = nach.reindex(pd.MultiIndex.from_arrays([kp, kf])).to_numpy()
        return out
    pb = np.full(len(W), np.nan)
    pb[~W['klein'].to_numpy()] = preisbasis(iw, ~W['klein'])
    pb[W['klein'].to_numpy()] = preisbasis(ih, W['klein'])
    W['preis_m2'] = pb * np.exp(W['lage_rel'])
else:
    gmi = pd.read_parquet(NAT / 'gitter_miete.parquet')
    gmi['zelle'] = gmi['n'].astype(np.int64) * 10_000_000 + gmi['e'].astype(np.int64)
    gmi = gmi.set_index('zelle')
    W['zelle'] = zelle[W['gi']]
    W['zensus_miete'] = gmi['miete_m2'].reindex(W['zelle']).to_numpy()
    W['zensus_whg'] = gmi['wohnungen'].reindex(W['zelle']).to_numpy()
    niveau = {}
    for n, d in W.groupby('gemeinde'):
        z = d.drop_duplicates('zelle').dropna(subset=['zensus_miete'])
        niveau[n] = float(np.average(z['zensus_miete'], weights=z['zensus_whg'])) if len(z) else float(np.nanmean(gmi['miete_m2']))
    W['lage_rel'] = W['lage_ln'] - W.groupby('gemeinde')['lage_ln'].transform('mean')
    a = V['miete']['lage_anteil']
    W['marktmiete_m2'] = W['gemeinde'].map(niveau) * np.exp(a * W['lage_rel'])
    W['miete_m2'] = np.where(W['rv'] == 'miete', W['marktmiete_m2'], np.nan)
    W['preis_m2'] = W['marktmiete_m2'] * 12 * V['preis']['vervielfaeltiger_de'] * np.exp((1 - a) * W['lage_rel'])

# --- 6. Bodenwert ------------------------------------------------------------------------------------------------------------
B = V['bodenwert']
wert = np.bincount(W['gi'], weights=(W['preis_m2'].fillna(0) * W['flaeche_m2']).to_numpy(), minlength=len(g))
alter = np.where(baujahr > 0, JAHR - baujahr, 40)
gebwert = g['wohn_bgf_m2'].to_numpy() * B['baukosten_m2_bgf'] * np.maximum(B['restwert_min'], 1 - alter / V['bauperiode']['nutzungsdauer'])
rest = np.maximum(wert - gebwert, 0.05 * wert)
# Grund je Gebäude: Grundfläche / GRZ der Umgebung (bebaute Fläche im 100-m-Umkreis), Wohnanteil
RB = B['raster_m']
bx0, by0 = x0, y0
nbx, nby = int((X.max() + 1000 - bx0) / RB) + 1, int((Y.max() + 1000 - by0) / RB) + 1
jx = ((X - bx0) / RB).astype(int).clip(0, nbx - 1); jy = ((Y - by0) / RB).astype(int).clip(0, nby - 1)
bebaut = np.zeros((nby, nbx)); np.add.at(bebaut, (jy, jx), g['flaeche_m2'].to_numpy(float))
grz = ndimage.uniform_filter(bebaut, 3) / (RB * RB)
grz_g = np.clip(grz[jy, jx], B['grz_min'], 0.6)
wa = np.where(g['bgf_m2'] > 0, g['wohn_bgf_m2'] / g['bgf_m2'].clip(lower=1), 0).clip(0, 1)
grund = g['flaeche_m2'].to_numpy(float) / grz_g * wa
rw = np.zeros((nby, nbx)); rg_ = np.zeros((nby, nbx))
ok = (wert > 0) & (grund > 0)
np.add.at(rw, (jy[ok], jx[ok]), rest[ok]); np.add.at(rg_, (jy[ok], jx[ok]), grund[ok])
s = B['glaettung_m'] / RB
boden_r = ndimage.gaussian_filter(rw, s) / np.maximum(ndimage.gaussian_filter(rg_, s), 1e-9)
gewicht_r = ndimage.gaussian_filter(rg_, s)
bodenwert = np.where(gewicht_r[jy, jx] > 1, boden_r[jy, jx], np.nan)

# --- Ausgabe -----------------------------------------------------------------------------------------------------------------
W['gebaeude'] = g['id'].to_numpy()[W['gi']]
aus = W[['id', 'gebaeude', 'flaeche_m2', 'haushalt', 'rv', 'mietdauer', 'miete_m2', 'marktmiete_m2', 'preis_m2']].rename(columns={'rv': 'rechtsverhaeltnis'})
aus['rechtsverhaeltnis'] = aus['rechtsverhaeltnis'].replace('', 'leer')
for c in ('miete_m2', 'marktmiete_m2'): aus[c] = aus[c].astype(float).round(2)
aus['preis_m2'] = aus['preis_m2'].astype(float).round(0)
aus.to_parquet(P.daten('wohnungen.parquet'), index=False)
lage_f = np.exp(lage_ln - np.average(lage_ln[wohn], weights=n_whg[wohn]))
gk = pd.DataFrame({'id': g['id'].to_numpy()[wohn], 'gemeinde': gemeinde[wohn], 'baujahr': baujahr[wohn].astype(np.int16), 'bauperiode_quelle': quelle_bj[wohn],
                   'eigentuemer': eigentuemer[wohn], 'lage': lage_f[wohn].round(3), 'jobs_30': jobs_30[z_geb][wohn].round(0).astype(np.int32),
                   'versorgung': versorgung[z_geb][wohn].astype(np.int32), 'gruen': gruen[wohn].round(2), 'laerm_db': laerm[wohn].round(0),
                   'bodenwert_m2': np.round(bodenwert[wohn], 0)})
gk.to_parquet(P.daten('gebaeude_markt.parquet'), index=False)

# --- Prüfung -----------------------------------------------------------------------------------------------------------------
bew = aus[aus['haushalt'] >= 0]
anteile_rv = (bew['rechtsverhaeltnis'].value_counts(normalize=True) * 100).round(1).to_dict()
pr = {'wohnungen': len(aus), 'bewohnt': len(bew), 'leer': int((aus['haushalt'] < 0).sum()),
      'leerstand_prozent': round(100 * float((aus['haushalt'] < 0).mean()), 1),
      'rechtsverhaeltnis_prozent': anteile_rv,
      'baujahr_quelle': pd.Series(quelle_bj[wohn]).value_counts().to_dict(),
      'miete_m2_mittel': {k: round(float(v), 2) for k, v in bew.groupby('rechtsverhaeltnis')['miete_m2'].mean().dropna().items()},
      'uebertragen_wohnungen': int(uebertragen.sum()) if AT else 0,
      'marktmiete_m2_median': round(float(aus['marktmiete_m2'].median()), 2), 'preis_m2_median': round(float(aus['preis_m2'].median()), 0),
      'lage': {'laerm_ueber_55db_prozent': round(100 * float(np.average(laerm[wohn] > 55, weights=n_whg[wohn])), 1),
               'gruen_mittel': round(float(np.average(gruen[wohn], weights=n_whg[wohn])), 3)}}
if AT:
    # Vergleich mit dem Mikrozensus (Bundesland): Rechtsverhältnis der Hauptwohnsitzwohnungen
    rv_bl = rg.set_index('merkmal').loc[bl_stadt]
    pr['mikrozensus_bundesland_prozent'] = {k: round(float(rv_bl[k]), 1) for k in ('hauseigentum', 'wohnungseigentum', 'gemeinde', 'genossenschaft', 'andere_hauptmiete', 'sonstige')}
    # Prüfung Bodenwert: Häuser (1–2 Wohnungen) je Gemeinde gegen die Baugrundpreise (A, geht nicht ins Modell ein)
    bgp = pd.read_parquet(NAT / 'immo_baugrund.parquet'); bgp = bgp[bgp['gkz'] != ''].set_index('gkz')['eur_m2']
    zeilen = []
    for n in sorted(set(gemeinde[wohn]) - {''}):
        s = (gemeinde == n) & klein & (n_whg > 0) & np.isfinite(bodenwert)
        k_ = gkz.get(n, '')
        if s.sum() >= 20 and k_ in bgp.index:
            zeilen.append({'gemeinde': n, 'gkz': k_, 'haeuser': int(s.sum()), 'bodenwert_sim': round(float(np.median(bodenwert[s])), 0),
                           'baugrund_amtlich': float(bgp[k_]), 'verhaeltnis': round(float(np.median(bodenwert[s]) / bgp[k_]), 2)})
    if len(zeilen) >= 3:
        d = pd.DataFrame(zeilen)
        pr['bodenwert_gegen_baugrund'] = {'gemeinden': zeilen, 'rangkorrelation': round(float(spearmanr(d['bodenwert_sim'], d['baugrund_amtlich'])[0]), 3),
                                          'median_verhaeltnis': round(float(d['verhaeltnis'].median()), 2),
                                          'mittlere_abweichung_prozent': round(float((d['verhaeltnis'] - 1).abs().mean() * 100), 1)}
else:
    # Prüfung Mieten: Zellmittel der simulierten Mieten gegen die Zensus-Nettokaltmiete (A, nur Niveau je Gemeinde im Modell)
    m = W[W['rv'] == 'miete'].groupby('zelle').agg(sim=('miete_m2', 'mean'), n=('miete_m2', 'size'), zensus=('zensus_miete', 'first'))
    m = m[(m['n'] >= 5) & m['zensus'].notna()]
    if len(m) > 20:
        pr['miete_gegen_zensus'] = {'zellen': len(m), 'korrelation': round(float(np.corrcoef(m['sim'], m['zensus'])[0, 1]), 3),
                                    'rangkorrelation': round(float(spearmanr(m['sim'], m['zensus'])[0]), 3),
                                    'mittlere_abweichung_prozent': round(float((m['sim'] / m['zensus'] - 1).abs().mean() * 100), 1)}
    gl = pd.read_parquet(NAT / 'gitter_leerstand.parquet')
    gl['zelle'] = gl['n'].astype(np.int64) * 10_000_000 + gl['e'].astype(np.int64)
    pr['zensus_leerstand_prozent'] = round(float(gl.set_index('zelle')['quote'].reindex(pd.Index(sorted(set(zelle[wohn])))).median()), 1)
json.dump(pr, open(P.daten('wohnungsmarkt.json'), 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in pr.items() if k != 'bodenwert_gegen_baugrund'}, ensure_ascii=False))
if 'bodenwert_gegen_baugrund' in pr:
    for z in pr['bodenwert_gegen_baugrund']['gemeinden']: print(' ', z)
    print({k: v for k, v in pr['bodenwert_gegen_baugrund'].items() if k != 'gemeinden'})
if 'miete_gegen_zensus' in pr: print(pr['miete_gegen_zensus'])
