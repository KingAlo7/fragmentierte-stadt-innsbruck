"""Betriebe als Agenten: OSM-Betriebe als Anker, übrige Arbeitsplätze auf der Nichtwohnfläche, Summe je Gemeinde amtlich.

Aufruf: python -m stadtsim.schritte.betriebe <stadt>
    -> daten/betriebe.parquet          id, gebaeude, lon, lat, gemeinde, branche, typ, name, arbeitsplaetze, quelle,
                                        osm, oeffnungszeiten, zimmer (Beherbergung), herleitung (wie die Arbeitsplätze geschätzt sind)
    -> daten/betriebe_pruefung.json    Arbeitsplätze je Gemeinde und Branche gegen die Vorgaben

Verfahren (nach der Betriebssynthese in SimMobility, Le et al. 2016, vereinfacht):
1. OSM-Betriebe (Schritt osm_betriebe) werden dem Gebäude zugeordnet, in dem sie liegen (sonst dem nächsten im Umkreis
   von 40 m). Größe = typische Größe der Art, bei flächenabhängigen Arten mindestens Nutzfläche / m² je Beschäftigtem.
2. Arbeitsplätze je Gemeinde: AT amtlich (Beschäftigte am Arbeitsort, anteilig für Gemeinden, die über das Gebiet
   hinausreichen). DE: nicht offen verfügbar; Summe = Erwerbstätige mit Wohnort im Gebiet, auf die Gemeinden verteilt
   nach Anker-Arbeitsplätzen und Nichtwohnfläche (Stufe L).
3. Was die Anker nicht abdecken, wird auf die Nichtwohnfläche der Gemeinde verteilt (Dichte je Inselnutzung) und dort
   als Betrieb ohne OSM-Eintrag angelegt. Seine Branche wird nach der Inselnutzung gezogen; die Gewichte werden so
   angepasst, dass die Branchenstruktur des Gebiets der des Landes folgt (AT: VGR; DE: Zensus am Wohnort).
4. Ganzzahlig gerundet, so dass die Summe je Gemeinde genau stimmt.
"""
import json, tomllib, zlib
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd, shapely
from shapely.geometry import shape
from stadtsim.profil import aus_argv

P = aus_argv()
V = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'betriebe.toml', 'rb'))
W = P.cfg['wohnen']
BR = ['A', 'B-E', 'F', 'G-I', 'J', 'K', 'L', 'M-N', 'O-Q', 'R-U']
rng = np.random.default_rng([P.cfg['synthese']['seed'], zlib.crc32(b'betriebe')])

g = gpd.read_parquet(P.daten('gebaeude.parquet'))
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'wohnanteil'])
g = g.merge(gw, on='id', how='left'); g['wohnanteil'] = g['wohnanteil'].fillna(0)
neben = g['osm_typ'].isin(W['typen_neben']).to_numpy() | (g['flaeche_m2'].to_numpy() < W['min_grundriss_m2'])
g['nicht_wohn_bgf'] = np.where(neben, 0, g['bgf_m2'] * (1 - g['wohnanteil']))
# Gemeinde je Gebäude aus den Grenzen
gem = gpd.GeoDataFrame([{'gemeinde': f['properties']['name'], 'geometry': shape(f['geometry'])} for f in P.json('daten', 'boundaries.geojson')['features']
                        if f['properties']['kind'] == 'gemeinde'], crs=4326)
pt = gpd.GeoDataFrame({'id': g['id']}, geometry=gpd.points_from_xy(g['lon'], g['lat']), crs=4326)
j = gpd.sjoin(pt, gem, how='left', predicate='within').drop_duplicates('id')
g['gemeinde'] = j.set_index('id')['gemeinde'].reindex(g['id']).to_numpy()
am = P.json('daten', 'arbeitsmarkt.json')['gemeinden']
bev = P.json('daten', 'bevoelkerung_gemeinden.json')['gemeinden']

def gelaende_flaechen():
    """Flächen der OSM-Betriebe (Spalte flaeche) und Schul-, Hochschul- und Klinikflächen der Landnutzung."""
    zeilen = [{'osm': e['osm'], 'geometry': shapely.from_wkt(e['flaeche'])} for e in P.json('daten', 'osm_betriebe.json') if e.get('flaeche')]
    for e in P.json('roh', 'osm', 'lu.json')['elements']:
        t = e.get('tags', {})
        if t.get('amenity') in ('school', 'university', 'college', 'hospital') or t.get('landuse') == 'education':
            try: geo = shapely.make_valid(shapely.Polygon([(q['lon'], q['lat']) for q in e['geometry']]))
            except Exception: continue
            if not geo.is_empty: zeilen.append({'osm': None, 'geometry': geo})
    gdf = gpd.GeoDataFrame(zeilen, crs=4326)
    gdf['gid'] = np.arange(len(gdf))
    gdf['flaeche_m2'] = gdf.to_crs(P.proj.epsg).area
    return gdf


# --- 1. OSM-Anker ------------------------------------------------------------------------------------------
osm = pd.DataFrame(P.json('daten', 'osm_betriebe.json'))
ap = gpd.GeoDataFrame(osm, geometry=gpd.points_from_xy(osm['lon'], osm['lat']), crs=4326)
gm = g.to_crs(P.proj.epsg); apm = ap.to_crs(P.proj.epsg)
drin = gpd.sjoin(apm[['geometry']], gm[['id', 'geometry']], how='left', predicate='within')
drin = drin[~drin.index.duplicated()]['id']
ohne = drin.isna()
if ohne.any():
    nah = gpd.sjoin_nearest(apm.loc[ohne, ['geometry']], gm[['id', 'geometry']], how='left', max_distance=40)
    drin.loc[ohne] = nah[~nah.index.duplicated()]['id'].reindex(drin.index[ohne]).to_numpy()
osm['gebaeude'] = drin.fillna(-1).astype(np.int64).to_numpy()
pos = g.set_index('id')
osm['gemeinde'] = [pos['gemeinde'].get(b) if b >= 0 else None for b in osm['gebaeude']]
fehlt = osm['gemeinde'].isna()
if fehlt.any():   # Anker ohne Gebäude: Gemeinde aus der Lage
    jj = gpd.sjoin(ap.loc[fehlt, ['geometry']], gem, how='left', predicate='within')
    osm.loc[fehlt, 'gemeinde'] = jj[~jj.index.duplicated()]['gemeinde'].to_numpy()
osm = osm[osm['gemeinde'].notna()].reset_index(drop=True)
# Gelände: eigene Fläche des OSM-Betriebs oder eine Schul-, Hochschul- oder Klinikfläche der Landnutzung, auf der er liegt.
# Die Nutzfläche flächenabhängiger Betriebe ist die BGF aller Gebäude auf dem Gelände (nicht nur des einen Gebäudes am
# Bezugspunkt), geteilt durch die Zahl der flächenabhängigen Betriebe darauf.
gel = gelaende_flaechen()
gel_m = gel.to_crs(P.proj.epsg)
geb_pt = gpd.GeoDataFrame({'id': g['id'], 'bgf': g['bgf_m2']}, geometry=gpd.points_from_xy(g['lon'], g['lat']), crs=4326).to_crs(P.proj.epsg)
jg = gpd.sjoin(geb_pt, gel_m[['gid', 'geometry']], how='inner', predicate='within')
gel_bgf = jg.groupby('gid')['bgf'].sum()
gel_gross = jg.sort_values('bgf').drop_duplicates('gid', keep='last').set_index('gid')['id']   # größtes Gebäude
eigen = osm['osm'].map(gel.dropna(subset=['osm']).set_index('osm')['gid'])
lage = gpd.sjoin(apm[['geometry']], gel_m[['gid', 'geometry', 'flaeche_m2']], how='left', predicate='within')
lage = lage.sort_values('flaeche_m2').loc[lambda d: ~d.index.duplicated(keep='first')]['gid']   # kleinstes umgebendes Gelände
osm['gelaende'] = eigen.fillna(lage.reindex(osm.index)).to_numpy()
flaechig = osm['je_m2'] > 0
# Doppelungen: Punkt auf dem Gelände eines gleichartigen Flächenobjekts mit gleichem oder leerem Namen
flaech_obj = osm[osm['osm'].str.startswith(('way', 'relation')) & osm['gelaende'].notna()]
schluessel = set(zip(flaech_obj['gelaende'], flaech_obj['art'], flaech_obj['name'].str.lower()))
leer_ok = set(zip(flaech_obj['gelaende'], flaech_obj['art']))
doppelt = osm['osm'].str.startswith('node').to_numpy() & osm['gelaende'].notna().to_numpy() & np.array([
    ((ge, a, n.lower()) in schluessel) or (n == '' and (ge, a) in leer_ok) for ge, a, n in zip(osm['gelaende'], osm['art'], osm['name'])], bool)
osm = osm[~np.asarray(doppelt)].reset_index(drop=True); flaechig = osm['je_m2'] > 0
# Bezugsgebäude flächenabhängiger Betriebe auf einem Gelände: dessen größtes Gebäude
mit_gel = flaechig & osm['gelaende'].notna()
osm.loc[mit_gel, 'gebaeude'] = osm.loc[mit_gel, 'gelaende'].map(gel_gross).fillna(osm.loc[mit_gel, 'gebaeude']).astype(np.int64)
# Fläche anteilig nach typischer Größe auf alle Betriebe desselben Geländes bzw. Gebäudes; im Gebäude nur die
# Nichtwohnfläche (Wohngeschoße und die Flächen der anderen Läden im selben Haus zählen nicht mit)
gew_ = osm['groesse'].clip(lower=1).astype(float)
summe_gel = gew_[mit_gel].groupby(osm.loc[mit_gel, 'gelaende']).sum()
im_geb = ~mit_gel & (osm['gebaeude'] >= 0)
summe_geb = gew_[im_geb].groupby(osm.loc[im_geb, 'gebaeude']).sum()
nw = pos['nicht_wohn_bgf']
nutz = np.where(mit_gel, osm['gelaende'].map(gel_bgf).fillna(0) * gew_ / osm['gelaende'].map(summe_gel).fillna(1),
                [nw.get(b, 0) * w_ / summe_geb.get(b, w_) if b >= 0 else 0 for b, w_ in zip(osm['gebaeude'], gew_)])
osm['nutzflaeche_m2'] = np.round(nutz)
obergrenze = osm['typ'].map(V.get('obergrenze', {})).fillna(np.inf).to_numpy()
osm['soll'] = np.where(flaechig, np.maximum(osm['groesse'], np.minimum(nutz / osm['je_m2'].where(flaechig, 1), obergrenze)), osm['groesse']).astype(float)
zahl = lambda x: f'{x:,.0f}'.replace(',', ' ')
osm['herleitung'] = np.where(flaechig, [f"Nutzfläche {zahl(n)} m² / {j:g} m² je Arbeitsplatz (mindestens {g_:g}" + (f", höchstens {o:g})" if np.isfinite(o) else ')')
                                        for n, j, g_, o in zip(nutz, osm['je_m2'], osm['groesse'], obergrenze)],
                             [f'typische Größe der Art: {g_:g}' for g_ in osm['groesse']])
# Beherbergung: nach Zimmern (OSM rooms/beds, sonst aus der Nutzfläche geschätzt) × Beschäftigte je Zimmer
B_ = V['beherbergung']
osm['zimmer'] = osm.get('zimmer', pd.Series(0, index=osm.index)).fillna(0).astype(int)
bh = osm['typ'].isin(B_['je_zimmer']).to_numpy()
geschaetzt = bh & (osm['zimmer'] <= 0)
osm.loc[geschaetzt, 'zimmer'] = np.maximum(1, np.round(nutz[geschaetzt] / B_['m2_je_zimmer'])).astype(int)
jz = osm['typ'].map(B_['je_zimmer']).fillna(0).to_numpy()
osm.loc[bh, 'soll'] = np.maximum(1.0, osm.loc[bh, 'zimmer'] * jz[bh])
osm.loc[bh, 'herleitung'] = [f"{z} Zimmer ({'aus der Nutzfläche, ' + str(B_['m2_je_zimmer']) + ' m² je Zimmer' if ge else 'OSM'}) × {j:g} Beschäftigte je Zimmer"
                             for z, ge, j in zip(osm.loc[bh, 'zimmer'], geschaetzt[bh], jz[bh])]
# Gebäude auf einem Gelände tragen keine weiteren Arbeitsplätze ohne OSM-Eintrag (sie sind durch den Anker abgedeckt)
auf_gelaende = set(jg.loc[jg['gid'].isin(osm.loc[mit_gel, 'gelaende']), 'id'])

# --- 2. Arbeitsplätze je Gemeinde ----------------------------------------------------------------------------
dichte = g['nutzung'].map(V['flaeche']).fillna(V['flaeche'].get('', 0.006)).to_numpy()
g['kapazitaet'] = g['nicht_wohn_bgf'] * dichte
# Fläche, die schon von Ankern belegt ist, nicht doppelt zählen: je Anker-Arbeitsplatz die Dichte abziehen
belegt = osm[osm['gebaeude'] >= 0].groupby('gebaeude')['soll'].sum()
g['kapazitaet'] = np.maximum(0, g['kapazitaet'] - g['id'].map(belegt).fillna(0).to_numpy())
g.loc[g['id'].isin(auf_gelaende), 'kapazitaet'] = 0
ziel, herkunft = {}, {}
for nm in gem['gemeinde']:
    a, b = am.get(nm, {}), bev.get(nm, {})
    teil = b.get('einwohner_im_gebiet', 0) / max(b.get('einwohner_raster', 1), 1) if b else 0
    if a.get('arbeitsplaetze'):
        ziel[nm] = a['arbeitsplaetze'] * teil; herkunft[nm] = 'amtlich (Beschäftigte am Arbeitsort)' + (f', {teil:.0%} im Gebiet' if teil < 0.995 else '')
# Gemeinden ohne amtliche Zahl (DE): Erwerbstätige mit Wohnort dort, gesamt verteilt nach Anker-Arbeitsplätzen und Kapazität
offen = [nm for nm in gem['gemeinde'] if nm not in ziel]
if offen:
    erw = 0.0
    for nm in offen:
        a, b = am.get(nm), bev.get(nm)
        if not a or not b: continue
        teil = b['einwohner_im_gebiet'] / max(b['einwohner_raster'], 1)
        if 'm' in b['alter']: ew15 = (sum(b['alter']['m'][15:]) + sum(b['alter']['w'][15:])) * teil
        else: ew15 = sum(v or 0 for v, lo in zip(b['alter']['gesamt'], b['alter']['gruppen']) if lo >= 16) * teil + (b['alter']['gesamt'][3] or 0) * teil / 6
        erw += ew15 * a.get('erwerbstaetige_anteil_15plus', 0)
    gew = {nm: osm.loc[osm['gemeinde'] == nm, 'soll'].sum() + g.loc[g['gemeinde'] == nm, 'kapazitaet'].sum() for nm in offen}
    s = sum(gew.values()) or 1
    for nm in offen:
        ziel[nm] = erw * gew[nm] / s; herkunft[nm] = 'geschätzt: Erwerbstätige am Wohnort im Gebiet, verteilt nach Betrieben und Nichtwohnfläche'

# --- 3. Branchenziel des Gebiets ------------------------------------------------------------------------------
land_mix = {}
if any(a.get('land') == 'AT' for a in am.values()):
    land_mix = next(a['branchen'] for a in am.values() if a.get('land') == 'AT')
else:   # DE: Zensus-Wirtschaftszweige am Wohnort, auf A*10 umgelegt (Aufteilung der Sammelgruppen nach [arbeit.de_aufteilung])
    auf = V['arbeit']['de_aufteilung']
    summe = {k: 0.0 for k in BR}
    for a in am.values():
        if a.get('land') != 'DE': continue
        for k, v in a['branchen_wohnort'].items():
            for ziel_k, f in auf[k].items(): summe[ziel_k] += v * f
    t = sum(summe.values()) or 1
    land_mix = {k: v / t for k, v in summe.items()}
J = sum(ziel.values())
anker_br = osm.groupby('branche')['soll'].sum()
gewichte = {nu: {k: float(w.get(k, 0)) for k in BR} for nu, w in V['nutzung'].items()}
nutz_g = g['nutzung'].where(g['nutzung'].isin(list(gewichte)), '')

# --- 4. Je Gemeinde: Anker skalieren, Rest auf die Kapazität ---------------------------------------------------
KAPPE = V['arbeit']['anker_anteil_max']   # Anker höchstens so viel der Arbeitsplätze, Rest auf die Fläche (überschätzte Großflächen)
zeilen, pruef = [], {}
faktor = {k: 1.0 for k in BR}
for runde in range(8):   # Branchengewichte anpassen, bis die Branchensumme des Gebiets dem Landesmix folgt
    rest_br = {k: 0.0 for k in BR}; anker_ist = {k: 0.0 for k in BR}
    for nm, J_g in ziel.items():
        a = osm[osm['gemeinde'] == nm]; A_g = a['soll'].sum()
        s = min(1.0, KAPPE * J_g / A_g) if A_g > 0 else 1.0; A_g *= s
        for br, v in a.groupby('branche')['soll'].sum().items(): anker_ist[br] += v * s
        R = max(0.0, J_g - A_g)
        gg = g[(g['gemeinde'] == nm) & (g['kapazitaet'] > 0)]
        if R <= 0 or gg.empty: continue
        w = np.array([[gewichte[n][k] * faktor[k] for k in BR] for n in nutz_g.loc[gg.index]])
        w /= np.maximum(w.sum(1, keepdims=True), 1e-12)
        jobs = R * gg['kapazitaet'].to_numpy() / gg['kapazitaet'].sum()
        for i, k in enumerate(BR): rest_br[k] += float((jobs * w[:, i]).sum())
    ist = {k: anker_ist[k] + rest_br[k] for k in BR}
    for k in BR:
        if rest_br[k] > 0 and land_mix.get(k, 0) > 0:
            faktor[k] *= max(0.05, min(20, (land_mix[k] * J - anker_ist[k]) / rest_br[k])) ** 0.7
fehler_mix = sum(abs(ist[k] / J - land_mix.get(k, 0)) for k in BR) / 2 if J else 0


def runden(x, n):
    x = np.maximum(np.asarray(x, float), 0); b = np.floor(x).astype(int); r = int(round(n)) - b.sum()
    if r > 0: b[np.argsort(-(x - b))[:r]] += 1
    elif r < 0:
        for i in np.argsort(x - b)[:(-r)]: b[i] = max(0, b[i] - 1)
    return b


for nm, J_g in ziel.items():
    a = osm[osm['gemeinde'] == nm]; A_g = a['soll'].sum()
    s = min(1.0, KAPPE * J_g / A_g) if A_g > 0 else 1.0; A_g *= s
    R = max(0.0, J_g - A_g)
    gg = g[(g['gemeinde'] == nm) & (g['kapazitaet'] > 0)]
    werte = list(a['soll'] * s)
    if R > 0 and not gg.empty: werte += list(R * gg['kapazitaet'].to_numpy() / gg['kapazitaet'].sum())
    n = runden(werte, round(J_g))
    na = len(a)
    # jeder OSM-Betrieb mindestens ein Arbeitsplatz; der Überschuss geht bei den größten Einträgen ab
    n[:na] = np.where(a['groesse'].to_numpy() >= 1, np.maximum(n[:na], 1), n[:na])
    ueber = int(n.sum() - round(J_g))
    while ueber > 0:
        i = int(np.argmax(n)); weg = min(ueber, max(n[i] - 1, 0))
        if weg <= 0: break
        n[i] -= weg; ueber -= weg
    for (_, r), k in zip(a.iterrows(), n[:na]):
        zeilen.append((int(r['gebaeude']), r['lon'], r['lat'], nm, r['branche'], r['typ'], r['name'], int(k), 'osm',
                       r['osm'], r['oeffnungszeiten'], int(r['zimmer']),
                       r['herleitung'] + (f'; × {s:.2f} (Anker der Gemeinde auf die amtliche Beschäftigtenzahl skaliert)' if abs(s - 1) > 0.005 else '')))
    if R > 0 and not gg.empty:
        w = np.array([[gewichte[x][k] * faktor[k] for k in BR] for x in nutz_g.loc[gg.index]])
        w /= np.maximum(w.sum(1, keepdims=True), 1e-12)
        jobs = n[na:]
        # Zahl der Betriebe ohne OSM-Eintrag: amtliche Arbeitsstätten minus Anker (AT), sonst Arbeitsplätze / mittlere Größe
        ast = am.get(nm, {}).get('arbeitsstaetten')
        teil = bev.get(nm, {}).get('einwohner_im_gebiet', 0) / max(bev.get(nm, {}).get('einwohner_raster', 1), 1)
        n_syn = (ast * teil - na) if ast else R / V['arbeit']['mittlere_groesse_ersatz']
        n_syn = int(max((jobs > 0).sum(), min(jobs.sum(), round(n_syn))))
        # je Gebäude mindestens ein Betrieb, die übrigen unterproportional zur Arbeitsplatzzahl
        k_geb = (jobs > 0).astype(int)
        extra = n_syn - k_geb.sum()
        if extra > 0:
            k_geb += np.minimum(runden(jobs.astype(float) ** 0.7, extra), np.maximum(jobs - 1, 0))
        for (gi, r), kj, kb, p in zip(gg.iterrows(), jobs, k_geb, w):
            if kj <= 0: continue
            anteile = rng.dirichlet(np.full(kb, V['arbeit']['groessen_konzentration'])) if kb > 1 else np.array([1.0])
            for kk in runden(anteile * kj, kj):
                if kk <= 0: continue
                br = BR[rng.choice(len(BR), p=p)]
                zeilen.append((int(r['id']), r['lon'], r['lat'], nm, br, 'Betrieb ohne OSM-Eintrag', '', int(kk), 'synthetisch', '', '', 0,
                               'Rest der amtlichen Beschäftigten der Gemeinde, nach Nichtwohnfläche auf die Gebäude verteilt; Branche nach der Nutzung der Fläche'))
    pruef[nm] = {'arbeitsplaetze_ziel': round(J_g), 'herkunft': herkunft[nm], 'anker': int(len(a)), 'anker_arbeitsplaetze': round(A_g * s),
                 'arbeitsstaetten_amtlich': am.get(nm, {}).get('arbeitsstaetten')}

b = pd.DataFrame(zeilen, columns=['gebaeude', 'lon', 'lat', 'gemeinde', 'branche', 'typ', 'name', 'arbeitsplaetze', 'quelle', 'osm', 'oeffnungszeiten',
                                  'zimmer', 'herleitung'])
b.insert(0, 'id', np.arange(len(b), dtype=np.int64))
b = b.astype({'gebaeude': 'int64', 'arbeitsplaetze': 'int32', 'zimmer': 'int32'})
b.to_parquet(P.daten('betriebe.parquet'), compression='zstd', index=False)
je_g = b.groupby('gemeinde')['arbeitsplaetze'].sum(); n_g = b[b['arbeitsplaetze'] > 0].groupby('gemeinde').size()
for nm in pruef: pruef[nm].update(arbeitsplaetze=int(je_g.get(nm, 0)), betriebe=int(n_g.get(nm, 0)))
mix = (b.groupby('branche')['arbeitsplaetze'].sum() / b['arbeitsplaetze'].sum()).reindex(BR).fillna(0)
pr = {'betriebe': int((b['arbeitsplaetze'] > 0).sum()), 'arbeitsplaetze': int(b['arbeitsplaetze'].sum()), 'aus_osm': int((b['quelle'] == 'osm').sum()),
      'branchen': {k: round(float(v), 4) for k, v in mix.items()}, 'branchen_ziel': {k: round(v, 4) for k, v in land_mix.items()},
      'branchen_abweichung': round(float(sum(abs(mix[k] - land_mix.get(k, 0)) for k in BR) / 2), 4), 'gemeinden': pruef}
json.dump(pr, open(P.daten('betriebe_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"{pr['betriebe']} Betriebe ({pr['aus_osm']} aus OSM), {pr['arbeitsplaetze']} Arbeitsplätze | Branchenmix weicht "
      f"{100 * pr['branchen_abweichung']:.1f} % vom Ziel ab | " + ', '.join(f'{k} {100 * v:.0f}%' for k, v in mix.items()))
