"""Stadtmodell exportieren: der Vertrag zwischen Datenpipeline, Simulationskern und App (Schema-Version 3).

Aufruf: python -m stadtsim.schritte.export <stadt>   ->  staedte/<stadt>/modell/

  modell.json           Schema-Version, Stadt, Gebiet, Ebenen (Datei, Art, Herkunft, Stufe), Gütetabelle, Kennzahlen
  gebaeude.parquet      GeoParquet (WGS 84): je Gebäude Fläche, Höhe, Geschoße, Bruttogeschoßfläche, Nutzung, Herkunft
                        -> Startzustand für den Simulationskern
  gebaeude.pmtiles      Vektorkacheln der Gebäude für die App (Zoom 13–16)
  haushalte.parquet     synthetische Haushalte (id, gemeinde, gebaeude, typ, groesse)          -> Startzustand
  personen.parquet      synthetische Personen (id, haushalt, gebaeude, alter, geschlecht, rolle, status, betrieb) -> Startzustand
  betriebe.parquet      Betriebe (id, gebaeude, lon, lat, gemeinde, branche, typ, name, arbeitsplaetze, besetzt, einpendler,
                        quelle, oeffnungszeiten) -> Startzustand
  betriebe.pmtiles      Betriebe als Punkte für die Karte
  arbeit.json           Auswertung je Gemeinde: Arbeitsplätze, Branchen, Erwerbstätige, Pendler; Pendlerströme
  bevoelkerung.json     Auswertung für die App: je Gebiet (gesamt, Gemeinden, Stadtteile) Alterspyramide, Haushalte
                        nach Größe und Typ; 100-m-Raster mit Einwohnern, Anteil unter 18 / ab 65, Durchschnittsalter
  widmung.pmtiles       Flächenwidmung als Vektorkacheln (falls vorhanden)
  inseln.geojson, wohnen.geojson, grenzen.geojson, barrieren.geojson
  heat.json, netz.json, zaehlstellen.json, erreichbarkeit.json   (wie bisher, für die Ansichten)
  wirtschaft.json       Wirtschaftskreislauf (Phase E): Summen, Konsum je Zweck, Lieferungen zwischen Branchen, Gemeinden, Prüfung;
                        die Bilanz je Betrieb steht in betriebe.parquet/.pmtiles (umsatz, produktionswert, vorleistungen, personal …)
  wegenetz.bin.gz       Wege für Isochronen: zu Fuß und Rad (OSM), Auto (gerichtetes Straßennetz); Format: stadtsim/wegenetz.py
  wohnungen.parquet     Wohnungen (id, gebaeude, flaeche_m2, haushalt, rechtsverhaeltnis, mietdauer, miete_m2, marktmiete_m2, preis_m2)
  wohnungsmarkt.json    Wohnungsmarkt (Phase F): Kennzahlen, Prüfung, Klassengrenzen, Umzüge (Prüfung, Linien einer Stichprobe); je Gebäude in gebaeude.parquet/.pmtiles: baujahr,
                        eigentuemer, marktmiete_m2, preis_m2 (Mittel der Wohnungen), bodenwert_m2, laerm_db, leer (Wohnungen ohne Haushalt)
  verkehr.bin.gz        Verkehrssimulation: Netz mit Belastung und Fahrzeit je Stunde, Stichprobe echter Fahrten mit Route
                        (Partikel), Zählstellen gezählt gegen simuliert (Format: stadtsim/verkehrsfluss.py)

Die Nutzung je Gebäude ist die der Insel, in der es liegt (Kategorie und Bauform); dazu OSM-Typ, Adressen,
Wohnanteil, Wohnungen und Einwohner (Schritte gebaeude und wohnungen, Phase B). Ab Phase C kommen die Betriebe dazu.
"""
import datetime, json, shutil, subprocess, tomllib
import numpy as np
import geopandas as gpd
import shapely
from shapely.geometry import shape
from stadtsim.profil import aus_argv, WURZEL

SCHEMA = 3
P = aus_argv()
Z = P.pfad('modell'); Z.mkdir(exist_ok=True)
D = lambda n: P.daten(n)
GH = P.par['geschosshoehe_m']


def gdf_aus(fn):
    return gpd.read_file(fn) if fn.exists() else None


# --- Inseln (als GeoJSON mit Texten für den Inspektor) ---
def inseln(name, quelle):
    out = []
    for a in P.json('daten', quelle):
        ringe = [[(lo, la) for la, lo in r] for r in a['rings']]
        g = shapely.Polygon(ringe[0], ringe[1:])
        pr = {k: v for k, v in a.items() if k != 'rings'}
        for k in ('mix', 'bf', 'geb', 'poi', 'strassen'): pr[k] = json.dumps(pr.get(k), ensure_ascii=False)
        out.append({'type': 'Feature', 'geometry': shapely.geometry.mapping(shapely.set_precision(shapely.make_valid(g), 1e-5, mode='pointwise')), 'properties': pr})
    json.dump({'type': 'FeatureCollection', 'features': out}, open(Z / name, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    return len(out)


n_inseln = inseln('inseln.geojson', 'flaechen.json')
n_wohnen = inseln('wohnen.geojson', 'flaechen_wohnen.json')

# --- Gebäude (Bestand aus Schritt gebaeude, Wohnungen und Einwohner aus Schritt wohnungen) ---
g = gpd.read_parquet(D('gebaeude.parquet'))
WOHN = ['wohnungen', 'einwohner', 'wohnanteil']
if D('gebaeude_wohnen.parquet').exists():
    import pandas as pd
    w = pd.read_parquet(D('gebaeude_wohnen.parquet'), columns=['id'] + WOHN)
    g = g.merge(w, on='id', how='left')
for c in WOHN:
    if c not in g: g[c] = 0
g[['wohnungen', 'einwohner']] = g[['wohnungen', 'einwohner']].fillna(0).astype('int32')
spalten = ['id', 'lon', 'lat', 'flaeche_m2', 'hoehe_m', 'geschosse', 'bgf_m2', 'nutzung', 'bauform', 'osm_typ', 'adressen',
           'wohnanteil', 'wohnungen', 'einwohner', 'hoehe_quelle', 'quelle', 'geometry']
INFO = ['adresse', 'nutzungen', 'gruppe_nw', 'anteil_wohnen', 'kategorie']   # Schritt gebaeude_info: Adresse und Mischnutzung
if D('gebaeude_info.parquet').exists():
    import pandas as pd
    g = g.merge(pd.read_parquet(D('gebaeude_info.parquet'), columns=['id'] + INFO), on='id', how='left')
    g[INFO] = g[INFO].fillna({'adresse': '', 'nutzungen': '', 'gruppe_nw': '', 'anteil_wohnen': 0, 'kategorie': ''})
    spalten = spalten[:-1] + INFO + ['geometry']
# Wohnungsmarkt (Phase F): je Wohngebäude Baujahr, Eigentümer, Mittelwerte der Wohnungen, Bodenwert, Lärm
MARKT = ['baujahr', 'eigentuemer', 'marktmiete_m2', 'preis_m2', 'bodenwert_m2', 'laerm_db', 'leer']
if D('gebaeude_markt.parquet').exists() and D('wohnungen.parquet').exists():
    import pandas as pd
    gk = pd.read_parquet(D('gebaeude_markt.parquet'), columns=['id', 'baujahr', 'eigentuemer', 'bodenwert_m2', 'laerm_db'])
    wg = pd.read_parquet(D('wohnungen.parquet'), columns=['gebaeude', 'flaeche_m2', 'haushalt', 'marktmiete_m2', 'preis_m2'])
    wg['leer'] = wg['haushalt'] < 0
    for c in ('marktmiete_m2', 'preis_m2'): wg[c + '_f'] = wg[c] * wg['flaeche_m2']
    agg = wg.groupby('gebaeude').agg(fl=('flaeche_m2', 'sum'), mm=('marktmiete_m2_f', 'sum'), pr=('preis_m2_f', 'sum'), leer=('leer', 'sum'))
    agg['marktmiete_m2'] = (agg['mm'] / agg['fl']).round(2); agg['preis_m2'] = (agg['pr'] / agg['fl']).round(0)
    gk = gk.merge(agg[['marktmiete_m2', 'preis_m2', 'leer']], left_on='id', right_index=True, how='left')
    g = g.merge(gk, on='id', how='left')
    g['baujahr'] = g['baujahr'].fillna(0).astype('int16'); g['eigentuemer'] = g['eigentuemer'].fillna('')
    g['leer'] = g['leer'].fillna(0).astype('int16')
    spalten = spalten[:-1] + MARKT + ['geometry']
# Bevölkerung je Gebäude (Phase B, für die Ansicht Bevölkerung ohne Raster): Anteile unter 18 / ab 65, Durchschnittsalter,
# Haushalte mit Kindern (Paare und Alleinerziehende) und Alleinlebende; nur Privathaushalte
BEV = ['personen', 'u18', 'ab65', 'alter_mittel', 'hh', 'hh_kinder', 'hh_allein']
if D('personen.parquet').exists() and D('haushalte.parquet').exists():
    import pandas as pd
    pe_ = pd.read_parquet(D('personen.parquet'), columns=['gebaeude', 'alter'])
    pe_ = pe_[pe_['gebaeude'] >= 0]
    hh_ = pd.read_parquet(D('haushalte.parquet'), columns=['gebaeude', 'typ'])
    hh_ = hh_[(hh_['gebaeude'] >= 0) & (hh_['typ'] != 'anstalt')]
    ag = pe_.groupby('gebaeude')['alter'].agg(personen='size', u18=lambda a: (a < 18).sum(), ab65=lambda a: (a >= 65).sum(), alter_mittel='mean')
    hg = hh_.groupby('gebaeude')['typ'].agg(hh='size', hh_kinder=lambda t: t.isin(['paar_kinder', 'alleinerziehend']).sum(),
                                            hh_allein=lambda t: (t == 'allein').sum())
    bev_g = ag.join(hg, how='outer').fillna(0)
    bev_g['alter_mittel'] = bev_g['alter_mittel'].round(1)
    g = g.merge(bev_g[BEV].astype({'personen': 'int16', 'u18': 'int16', 'ab65': 'int16', 'hh': 'int16', 'hh_kinder': 'int16', 'hh_allein': 'int16'}),
                left_on='id', right_index=True, how='left')
    for c in BEV: g[c] = g[c].fillna(0)
    spalten = spalten[:-1] + BEV + ['geometry']
g[spalten].to_parquet(Z / 'gebaeude.parquet', compression='zstd', index=False)
wm = None
if D('wohnungsmarkt.json').exists() and 'marktmiete_m2' in g:
    import pandas as pd
    wm = P.json('daten', 'wohnungsmarkt.json')
    # Klassengrenzen für die Karte (Quintile der Wohngebäude)
    wg_ = g[g['wohnungen'] > 0]
    wm['stufen'] = {c: [round(float(x), 2 if c == 'marktmiete_m2' else 0) for x in np.nanpercentile(wg_[c].replace(0, np.nan).dropna(), [20, 40, 60, 80])]
                    for c in ('marktmiete_m2', 'preis_m2', 'bodenwert_m2') if wg_[c].notna().any()}
    if D('umzuege_pruefung.json').exists():
        wm['umzuege'] = P.json('daten', 'umzuege_pruefung.json')
        # Stichprobe der Umzüge des ersten Jahres innerhalb des Gebiets als Linien (von Gebäude zu Gebäude)
        u = pd.read_parquet(D('umzuege.parquet'))
        u = u[(u['art'] == 0) & (u['jahr'] == 1)]
        wpos = pd.read_parquet(D('wohnungen.parquet'), columns=['id', 'gebaeude']).merge(g[['id', 'lon', 'lat']].rename(columns={'id': 'gebaeude'}), on='gebaeude')
        wpos = wpos.set_index('id')
        u = u.sample(min(len(u), 3000), random_state=1) if len(u) else u
        a, bz = wpos.reindex(u['von']), wpos.reindex(u['nach'])
        wm['umzuege_linien'] = [[round(float(x1), 5), round(float(y1), 5), round(float(x2), 5), round(float(y2), 5), int(p_)]
                                for x1, y1, x2, y2, p_ in zip(a['lon'], a['lat'], bz['lon'], bz['lat'], u['personen']) if np.isfinite(x1) and np.isfinite(x2)]
    json.dump(wm, open(Z / 'wohnungsmarkt.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    pd.read_parquet(D('wohnungen.parquet')).to_parquet(Z / 'wohnungen.parquet', compression='zstd', index=False)


# --- Synthetische Bevölkerung ---
def bevoelkerung():
    if not (D('personen.parquet').exists() and D('haushalte.parquet').exists()): return None
    import pandas as pd
    from pyproj import Transformer
    shutil.copy(D('haushalte.parquet'), Z / 'haushalte.parquet')
    pe = pd.read_parquet(D('personen.parquet')); hh = pd.read_parquet(D('haushalte.parquet'))
    if D('personen_arbeit.parquet').exists():   # Erwerbsstatus und Arbeitsplatz (Schritt arbeit)
        pa_ = pd.read_parquet(D('personen_arbeit.parquet'), columns=['id', 'status', 'betrieb'])
        pe = pe.merge(pa_, on='id', how='left')
    else:
        pe['status'] = ''; pe['betrieb'] = -1
    pe['betrieb'] = pe['betrieb'].fillna(-1).astype('int64'); pe['status'] = pe['status'].fillna('')
    pe.to_parquet(Z / 'personen.parquet', compression='zstd', index=False)
    # Gebiet je Gebäude: Gemeinde des Haushalts, Stadtteil aus den Grenzen (Bezugspunkt des Gebäudes)
    pe = pe.merge(hh[['id', 'gemeinde']].rename(columns={'id': 'haushalt'}), on='haushalt', how='left')
    pos = g.set_index('id')[['lon', 'lat']]
    st = gpd.GeoDataFrame([{'name': f['properties']['name'], 'geometry': shape(f['geometry'])} for f in P.json('daten', 'boundaries.geojson')['features']
                           if f['properties']['kind'] == 'stadtteil'], crs=4326) if D('boundaries.geojson').exists() else None
    geb_st = pd.Series(dtype=object)
    if st is not None and len(st):
        pt = gpd.GeoDataFrame({'id': g['id']}, geometry=gpd.points_from_xy(g['lon'], g['lat']), crs=4326)
        j = gpd.sjoin(pt, st, how='inner', predicate='within').drop_duplicates('id')
        geb_st = j.set_index('id')['name']
    pe['stadtteil'] = pe['gebaeude'].map(geb_st)
    hh['stadtteil'] = hh['gebaeude'].map(geb_st)

    def auswertung(p, h):
        pyr = np.zeros((2, 21), int)
        np.add.at(pyr, (p['geschlecht'].to_numpy() - 1, np.minimum(p['alter'].to_numpy() // 5, 20)), 1)
        hp = h[h['typ'] != 'anstalt']
        return {'personen': len(p), 'haushalte': len(hp), 'anstalt': int((h['typ'] == 'anstalt').sum()),
                'alter_mittel': round(float(p['alter'].mean()), 1) if len(p) else None,
                'pyramide': {'m': pyr[0].tolist(), 'w': pyr[1].tolist()},
                'groessen': np.bincount(np.minimum(hp['groesse'].to_numpy(), 6), minlength=7)[1:].tolist(),
                'typen': {k: int(v) for k, v in hp['typ'].value_counts().items()},
                'status': {k: int(v) for k, v in p['status'].value_counts().items() if k}}

    gebiete = {'gesamt': auswertung(pe, hh)}
    gebiete['gemeinden'] = {n: auswertung(pe[pe['gemeinde'] == n], hh[hh['gemeinde'] == n]) for n in sorted(hh['gemeinde'].dropna().unique())}
    gebiete['stadtteile'] = {n: auswertung(pe[pe['stadtteil'] == n], hh[hh['stadtteil'] == n]) for n in sorted(pe['stadtteil'].dropna().unique())}
    # 100-m-Raster aus den Personen (Lage des Gebäudes)
    q = pe[pe['gebaeude'] >= 0].join(pos, on='gebaeude')
    x, y = Transformer.from_crs(4326, 3035, always_xy=True).transform(q['lon'].to_numpy(), q['lat'].to_numpy())
    q = q.assign(n=(np.floor(y / 100) * 100).astype(int), e=(np.floor(x / 100) * 100).astype(int))
    z = q.groupby(['n', 'e']).agg(ew=('id', 'size'), u18=('alter', lambda a: (a < 18).sum()), ue65=('alter', lambda a: (a >= 65).sum()),
                                  am=('alter', 'mean')).reset_index()
    lo, la = Transformer.from_crs(3035, 4326, always_xy=True).transform(z['e'].to_numpy() + 50.0, z['n'].to_numpy() + 50.0)
    gebiete['raster'] = {'spalten': ['lon', 'lat', 'einwohner', 'unter18', 'ab65', 'alter_mittel'],
                         'zellen': [[round(a, 5), round(b, 5), int(c), int(d), int(e), round(float(f), 1)]
                                    for a, b, c, d, e, f in zip(lo, la, z['ew'], z['u18'], z['ue65'], z['am'])]}
    sp = D('synthese_pruefung.json')
    if sp.exists(): gebiete['pruefung'] = {k: v for k, v in json.load(open(sp, encoding='utf8')).items() if k != 'gemeinden'}
    json.dump(gebiete, open(Z / 'bevoelkerung.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    return gebiete


bev = bevoelkerung()


# --- Betriebe und Arbeit ---
def arbeit():
    if not (D('betriebe.parquet').exists() and D('personen_arbeit.parquet').exists()): return None
    import pandas as pd
    b = pd.read_parquet(D('betriebe.parquet'))
    bes = pd.read_parquet(D('betriebe_besetzung.parquet'))
    b = b.merge(bes, on='id', how='left').fillna({'besetzt': 0, 'einpendler': 0})
    b = b[b['arbeitsplaetze'] > 0]
    b = b.astype({'besetzt': 'int32', 'einpendler': 'int32'})
    bil_spalten = []
    if D('betriebe_bilanz.parquet').exists():   # Phase E: Jahresbilanz je Betrieb (Euro)
        bil = pd.read_parquet(D('betriebe_bilanz.parquet'))
        b = b.merge(bil, on='id', how='left')
        bil_spalten = [c for c in bil.columns if c != 'id']
    b.to_parquet(Z / 'betriebe.parquet', compression='zstd', index=False)
    extra = [c for c in ('zimmer', 'herleitung') if c in b]   # wie die Arbeitsplätze geschätzt sind (Aufschlüsselung in der App)
    bg = gpd.GeoDataFrame(b[['id', 'branche', 'typ', 'name', 'arbeitsplaetze', 'besetzt', 'einpendler', 'quelle', 'oeffnungszeiten', 'gemeinde'] + extra + bil_spalten],
                          geometry=gpd.points_from_xy(b['lon'], b['lat']), crs=4326)
    pmtiles(bg, 'betriebe.pmtiles', 'betriebe', 11, 16)
    pa_ = pd.read_parquet(D('personen_arbeit.parquet'))
    pe = pd.read_parquet(D('personen.parquet'), columns=['id', 'haushalt']).merge(
        pd.read_parquet(D('haushalte.parquet'), columns=['id', 'gemeinde']).rename(columns={'id': 'haushalt'}), on='haushalt')
    pa_ = pa_.merge(pe[['id', 'gemeinde']], on='id', how='left')
    et = pa_[pa_['status'] == 'erwerbstaetig']
    od = et.groupby(['gemeinde', 'arbeitsgemeinde']).size()
    gem = sorted(set(b['gemeinde']) | set(et['gemeinde'].dropna()))
    aus = {}
    for n in gem:
        bb = b[b['gemeinde'] == n]; ee = et[et['gemeinde'] == n]
        aus[n] = {'arbeitsplaetze': int(bb['arbeitsplaetze'].sum()), 'betriebe': int(len(bb)), 'betriebe_osm': int((bb['quelle'] == 'osm').sum()),
                  'branchen': {k: int(v) for k, v in bb.groupby('branche')['arbeitsplaetze'].sum().items()},
                  'erwerbstaetige': int(len(ee)), 'binnen': int((ee['arbeitsgemeinde'] == n).sum()),
                  'auspendler_im_gebiet': int(((ee['arbeitsgemeinde'] != n) & (ee['arbeitsgemeinde'] != 'außerhalb')).sum()),
                  'auspendler_nach_aussen': int((ee['arbeitsgemeinde'] == 'außerhalb').sum()),
                  'einpendler_im_gebiet': int(((et['arbeitsgemeinde'] == n) & (et['gemeinde'] != n)).sum()),
                  'einpendler_von_aussen': int(bb['einpendler'].sum()),
                  'status': {k: int(v) for k, v in pa_[pa_['gemeinde'] == n]['status'].value_counts().items()}}
    mitte = {n: [float(b.loc[b['gemeinde'] == n, 'lon'].median()), float(b.loc[b['gemeinde'] == n, 'lat'].median())] for n in gem if (b['gemeinde'] == n).any()}
    stroeme = [{'von': v, 'nach': z, 'personen': int(c)} for (v, z), c in od.items() if v != z and c >= 10]
    ap = json.load(open(D('arbeit_pruefung.json'), encoding='utf8'))
    out = {'gemeinden': aus, 'mitte': mitte, 'stroeme': stroeme,
           'gesamt': {k: ap[k] for k in ('erwerbstaetige', 'mit_betrieb_im_gebiet', 'auspendler_nach_aussen', 'arbeitsplaetze', 'einpendler_von_aussen',
                                         'arbeitsweg_km_median', 'arbeitsweg_km_mittel', 'status')},
           'branchen': {k: int(v) for k, v in b.groupby('branche')['arbeitsplaetze'].sum().items()}, 'betriebe': int(len(b))}
    json.dump(out, open(Z / 'arbeit.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    return out


def pmtiles(gdf, name, layer, minz, maxz, max_kb=500):
    """max_kb: Obergrenze je Kachel; darüber vereinfacht GDAL die Kachel (Gebäude mit vielen Spalten brauchen mehr)."""
    ziel = Z / name
    if ziel.exists(): ziel.unlink()
    gdf.to_crs(4326).to_file(ziel, driver='PMTiles', layer=layer, engine='pyogrio',
                            layer_options={'MINZOOM': minz, 'MAXZOOM': maxz},
                            dataset_options={'NAME': layer, 'MINZOOM': minz, 'MAXZOOM': maxz, 'MAX_SIZE': max_kb * 1000})   # Zoombereich der Datei (GDAL-Vorgabe wäre 0–5)


pmtiles(g[['id', 'hoehe_m', 'geschosse', 'nutzung', 'bauform', 'wohnungen', 'einwohner', 'hoehe_quelle'] + [c for c in INFO + MARKT + BEV if c in g] + ['geometry']],
        'gebaeude.pmtiles', 'gebaeude', 13, 16, max_kb=3000)
arb = arbeit()
w = gdf_aus(D('widmung.geojson'))
if w is not None: pmtiles(w, 'widmung.pmtiles', 'widmung', 11, 15)

# --- kleine Ebenen und Ansichtsdaten ---
# Grenzen mit einem Beschriftungspunkt je Gemeinde (größter Teil), damit Namen nicht mehrfach erscheinen
gr = P.json('daten', 'boundaries.geojson')
kern_mitte = None
for f in list(gr['features']):
    if f['properties']['kind'] != 'gemeinde': continue
    gg = shape(f['geometry']); gg = max(getattr(gg, 'geoms', [gg]), key=lambda x: x.area)
    pt = gg.representative_point()
    gr['features'].append({'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [round(pt.x, 5), round(pt.y, 5)]},
                           'properties': {'name': f['properties']['name'], 'kind': 'beschriftung'}})
    if f['properties']['name'] == P['kernstadt']: kern_mitte = [round(pt.x, 5), round(pt.y, 5)]
json.dump(gr, open(Z / 'grenzen.geojson', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
for quelle, ziel in (('lines.geojson', 'barrieren.geojson'), ('heat.json', 'heat.json'), ('wirtschaft.json', 'wirtschaft.json'),
                     ('netz.json', 'netz.json'), ('traffic.json', 'zaehlstellen.json'), ('erreichbarkeit.json', 'erreichbarkeit.json')):
    if D(quelle).exists(): shutil.copyfile(D(quelle), Z / ziel)

# --- Verkehrssimulation (Phase D3/D4): Netz mit Belastung je Stunde, Stichprobe der Fahrten, Zählstellenvergleich ---
vf = None
if D('verkehr_pruefung.json').exists() and D('verkehr_sim.parquet').exists():
    from stadtsim import verkehrsfluss
    vf = verkehrsfluss.export(P, Z / 'verkehr.bin.gz')

# Gebäude je Kategorie (für Filter und Legende der Ansicht Gebäude): Kategorie -> [Gruppe, Anzahl Gebäude]
kat_zaehlung = {}
if 'nutzungen' in g:
    _G = tomllib.load(open(WURZEL / 'stadtsim' / 'vorgaben' / 'gebaeude.toml', 'rb'))
    _gruppe = {v[0]: v[1] for v in _G['kategorien'].values()} | {'Wohnen': 'wohnen'} | {v: _G['branche_gruppe'][k] for k, v in _G['ohne_osm'].items()}
    for teil in g['nutzungen'].str.split(' · ').explode().dropna():
        k = teil.rsplit(' ', 2)[0] if teil.endswith('%') else teil
        if k: kat_zaehlung.setdefault(k, [_gruppe.get(k, 'dienst'), 0])[1] += 1

# --- Erreichbarkeit: Reisezeiten zwischen Verkehrszellen und Einrichtungen (Ansicht Erreichbarkeit vom Gebäude aus) ---
# Wegenetz für Isochronen (zu Fuß, Rad aus OSM; Auto aus dem Straßennetz der Simulation)
wn = None
pbf_ = P.pfad(P['quellen']['osm_pbf'])
if pbf_.exists() and D('strassen_links.parquet').exists():
    from stadtsim import wegenetz
    wn = wegenetz.export(P, pbf_, Z / 'wegenetz.bin.gz')
ez = None
if D('reisezeiten.npz').exists() and D('betriebe.parquet').exists():
    from stadtsim import erreichbarkeit_export
    ez = erreichbarkeit_export.export(P, Z / 'reisezeiten.bin.gz', ['Supermarkt', 'Bäckerei', 'Volksschule', 'Mittelschule', 'Gymnasium (AHS)',
        'Kindergarten', 'Arztpraxis', 'Zahnarzt', 'Apotheke', 'Krankenhaus', 'Post', 'Bank', 'Restaurant', 'Café', 'Sportanlage', 'Bibliothek',
        'Universität', 'Fachhochschule, Kolleg', 'Berufsschule', 'Berufsbildende höhere Schule', 'Pflegeheim'])

# --- modell.json ---
hk = P.json('daten', 'herkunft.json') if D('herkunft.json').exists() else {}
guete = P.json('daten', 'guete.json') if D('guete.json').exists() else []
stufe = lambda ebene: next((r['stufe'] for r in guete if r['ebene'].startswith(ebene)), '')
quelle = lambda ebene: next((r['quelle'] for r in guete if r['ebene'].startswith(ebene)), '')
ebenen = [
    {'id': 'inseln', 'datei': 'inseln.geojson', 'art': 'geojson', 'titel': 'Inseln der fragmentierten Stadt', 'anzahl': n_inseln,
     'quelle': quelle('Landnutzung'), 'stufe': stufe('Landnutzung')},
    {'id': 'wohnen', 'datei': 'wohnen.geojson', 'art': 'geojson', 'titel': 'Bauformen des Wohnens', 'anzahl': n_wohnen,
     'quelle': quelle('Gebäude'), 'stufe': stufe('Gebäude')},
    {'id': 'gebaeude', 'datei': 'gebaeude.pmtiles', 'art': 'pmtiles', 'layer': 'gebaeude', 'titel': 'Gebäude', 'anzahl': len(g),
     'quelle': quelle('Gebäude'), 'stufe': stufe('Gebäude')},
    {'id': 'grenzen', 'datei': 'grenzen.geojson', 'art': 'geojson', 'titel': 'Gemeinde- und Stadtteilgrenzen', 'quelle': quelle('Grenzen'), 'stufe': stufe('Grenzen')},
    {'id': 'barrieren', 'datei': 'barrieren.geojson', 'art': 'geojson', 'titel': 'Barrieren (Autobahn, Bahn, Fluss)', 'quelle': 'OSM', 'stufe': 'C'},
    {'id': 'heatmap', 'datei': 'heat.json', 'art': 'raster-json', 'titel': 'Dichte je Kategorie', 'quelle': 'OSM, Widmung', 'stufe': 'C'},
    {'id': 'verkehr', 'datei': 'netz.json', 'art': 'netz-json', 'titel': 'Kfz-Verkehr (Gravitationsmodell)', 'quelle': quelle('Verkehr'), 'stufe': stufe('Verkehr')},
]
if wm:
    ebenen.append({'id': 'wohnungsmarkt', 'datei': 'wohnungsmarkt.json', 'art': 'json', 'titel': 'Wohnungsmarkt: Mieten, Preise, Bodenwert',
                   'layer': 'gebaeude', 'quelle': quelle('Wohnungsmarkt: Mieten'), 'stufe': stufe('Wohnungsmarkt: Mieten')})
if (Z / 'widmung.pmtiles').exists():
    ebenen.append({'id': 'widmung', 'datei': 'widmung.pmtiles', 'art': 'pmtiles', 'layer': 'widmung', 'titel': 'Flächenwidmung', 'quelle': 'amtlich', 'stufe': 'A'})
if (Z / 'zaehlstellen.json').exists():
    ebenen.append({'id': 'zaehlstellen', 'datei': 'zaehlstellen.json', 'art': 'json', 'titel': 'Verkehrszählstellen', 'quelle': 'Land Tirol, ASFINAG', 'stufe': 'A'})
if arb:
    ebenen.append({'id': 'arbeit', 'datei': 'arbeit.json', 'art': 'arbeit-json', 'titel': 'Arbeit und Pendler', 'anzahl': arb['gesamt']['arbeitsplaetze'],
                   'quelle': quelle('Erwerbsstatus'), 'stufe': stufe('Erwerbsstatus')})
    ebenen.append({'id': 'betriebe', 'datei': 'betriebe.pmtiles', 'art': 'pmtiles', 'layer': 'betriebe', 'titel': 'Betriebe', 'anzahl': arb['betriebe'],
                   'quelle': quelle('Betriebe'), 'stufe': stufe('Betriebe')})
if bev:
    ebenen.append({'id': 'bevoelkerung', 'datei': 'bevoelkerung.json', 'art': 'bevoelkerung-json', 'titel': 'Synthetische Bevölkerung',
                   'anzahl': bev['gesamt']['personen'], 'quelle': quelle('Synthetische Bevölkerung'), 'stufe': stufe('Synthetische Bevölkerung')})
    ebenen.append({'id': 'personen', 'datei': 'personen.parquet', 'art': 'parquet', 'titel': 'Personen (Startzustand)', 'anzahl': bev['gesamt']['personen']})
    ebenen.append({'id': 'haushalte', 'datei': 'haushalte.parquet', 'art': 'parquet', 'titel': 'Haushalte (Startzustand)', 'anzahl': bev['gesamt']['haushalte']})
if (Z / 'wirtschaft.json').exists():
    ebenen.append({'id': 'wirtschaft', 'datei': 'wirtschaft.json', 'art': 'wirtschaft-json', 'titel': 'Wirtschaftskreislauf (Umsätze, Bilanzen, Lieferungen, Gemeinden)',
                   'quelle': quelle('Wirtschaft:'), 'stufe': stufe('Wirtschaft:')})
if vf:
    ebenen.append({'id': 'verkehrsfluss', 'datei': 'verkehr.bin.gz', 'art': 'verkehr-bin', 'titel': 'Verkehrssimulation (Kfz-Fahrten, Belastung je Stunde)',
                   'anzahl': vf['fahrten'], 'quelle': quelle('Verkehrssimulation'), 'stufe': stufe('Verkehrssimulation')})
if ez:
    ebenen.append({'id': 'reisezeiten', 'datei': 'reisezeiten.bin.gz', 'art': 'reisezeiten-bin', 'titel': 'Reisezeiten zwischen Verkehrszellen (R5)',
                   'anzahl': ez['zellen'], 'quelle': quelle('Erreichbarkeit'), 'stufe': stufe('Erreichbarkeit')})
if wn:
    ebenen.append({'id': 'wegenetz', 'datei': 'wegenetz.bin.gz', 'art': 'wegenetz-bin', 'titel': 'Wegenetz (zu Fuß, Rad, Auto) für Isochronen',
                   'anzahl': wn['fuss_kanten'], 'quelle': 'OpenStreetMap (Fuß- und Radwege), Straßennetz der Verkehrssimulation (Auto)', 'stufe': 'C'})
if (Z / 'erreichbarkeit.json').exists():
    ebenen.append({'id': 'erreichbarkeit', 'datei': 'erreichbarkeit.json', 'art': 'erreichbarkeit-json', 'titel': 'Erreichbarkeit der Inseln',
                   'quelle': quelle('Erreichbarkeit'), 'stufe': stufe('Erreichbarkeit')})
try: commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=WURZEL, capture_output=True, text=True).stdout.strip()
except OSError: commit = ''
s, w_, n, e = P.bbox
meta = {'schema': SCHEMA, 'id': P.id, 'name': P['name'], 'kernstadt': P['kernstadt'], 'land': P.cfg.get('land', ''),
        'bbox': [w_, s, e, n], 'mitte': kern_mitte or [(w_ + e) / 2, (s + n) / 2], 'epsg': P.proj.epsg,
        'erstellt': datetime.date.today().isoformat(), 'commit': commit,
        'ebenen': ebenen, 'guete': guete, 'herkunft': hk,
        'gebaeude_gruppen': {k: {'titel': v[0], 'farbe': v[1]} for k, v in tomllib.load(open(WURZEL / 'stadtsim' / 'vorgaben' / 'gebaeude.toml', 'rb'))['gruppen'].items()},
        'gebaeude_kategorien': kat_zaehlung,
        'kennzahlen': {'gebaeude': len(g), 'inseln': n_inseln, 'wohn_teilflaechen': n_wohnen,
                       'bgf_m2': int(g['bgf_m2'].sum()), 'anteil_hoehe_gemessen': round(float((g['hoehe_quelle'] == 'gemessen').mean()), 3),
                       'wohnungen': int(g['wohnungen'].sum()), 'einwohner': int(g['einwohner'].sum()),
                       'wohngebaeude': int((g['wohnungen'] > 0).sum()),
                       'personen': bev['gesamt']['personen'] if bev else 0, 'haushalte': bev['gesamt']['haushalte'] if bev else 0,
                       'betriebe': arb['betriebe'] if arb else 0, 'arbeitsplaetze': arb['gesamt']['arbeitsplaetze'] if arb else 0}}
json.dump(meta, open(Z / 'modell.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
# Liste aller Städte mit Modell (für die App, auch statisch auf GitHub Pages)
liste = []
for mj in sorted(WURZEL.glob('staedte/*/modell/modell.json')):
    x = json.load(open(mj, encoding='utf8'))
    liste.append({'id': x['id'], 'name': x['name'], 'land': x.get('land', ''), 'mitte': x['mitte']})
json.dump(liste, open(WURZEL / 'staedte' / 'index.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
groesse = sum(f.stat().st_size for f in Z.iterdir()) / 1e6
print(f"modell/ {len(list(Z.iterdir()))} Dateien, {groesse:.1f} MB | {len(g)} Gebäude, {n_inseln} Inseln")
