"""Stichproben zur Bevölkerung: Vergleich mit Daten, die das Modell nicht verwendet (reality check).

Aufruf: python -m stadtsim.schritte.stichproben <stadt>   ->  daten/stichproben_bevoelkerung.json

1. Wohnungen je Gebäude gegen OSM building:flats (wo eingetragen; das Modell verteilt die Wohnungen einer Rasterzelle nach
   Fläche und kennt diese Angabe nicht).
2. Deutschland: Haushaltstypen und Anteil unter 18 Jahren je 100-m-Zelle gegen den Zensus 2022. Die Typen und Größen der
   Zelle steuern seit Dezember 2026 die Verteilung der Haushalte; der Anteil unter 18 Jahren bleibt eine unabhängige Prüfung.
3. Je Stadtteil: Anteil unter 15 Jahren, Einpersonenhaushalte, Paare mit Kindern (zum Vergleich mit der Stadtstatistik;
   Vergleichswerte aus stichproben.toml [bevoelkerung], falls vorhanden).
"""
import json, tomllib
import numpy as np, pandas as pd, geopandas as gpd, shapely
from scipy.stats import spearmanr
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
out = {}
g = gpd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat', 'geometry'])
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'wohnungen'])

# 1. building:flats
pts = []
for e in P.json('roh', 'osm', 'bld.json')['elements']:
    t = e.get('tags', {}); f = t.get('building:flats')
    try: f = int(str(f).split(';')[0])
    except (TypeError, ValueError): continue
    geo = e.get('geometry')
    if 'lat' in e: lo, la = e['lon'], e['lat']
    elif geo: lo, la = np.mean([p['lon'] for p in geo]), np.mean([p['lat'] for p in geo])
    else: continue
    if f > 0: pts.append((lo, la, f))
if len(pts) >= 10:
    p = gpd.GeoDataFrame({'osm': [x[2] for x in pts]}, geometry=gpd.points_from_xy([x[0] for x in pts], [x[1] for x in pts]), crs=4326)
    j = gpd.sjoin(p, g[['id', 'geometry']], predicate='within').merge(gw, on='id').drop_duplicates('id')
    r = j['wohnungen'] / j['osm']
    klassen = []
    for lo, hi, t in ((1, 2, '1–2'), (3, 6, '3–6'), (7, 12, '7–12'), (13, 10 ** 6, '13 und mehr')):
        s = j[(j['osm'] >= lo) & (j['osm'] <= hi)]
        if len(s): klassen.append({'klasse': t, 'gebaeude': len(s), 'modell_mittel': round(float(s['wohnungen'].mean()), 1), 'osm_mittel': round(float(s['osm'].mean()), 1)})
    out['wohnungen_je_gebaeude'] = {'quelle': 'OpenStreetMap building:flats', 'gebaeude': len(j), 'summe_osm': int(j['osm'].sum()),
                                    'summe_modell': int(j['wohnungen'].sum()), 'rangkorrelation': round(float(spearmanr(j['osm'], j['wohnungen'])[0]), 2),
                                    'median_modell_zu_osm': round(float(r.median()), 2), 'innerhalb_30_prozent': round(float(((r > 0.7) & (r < 1.3)).mean()), 2),
                                    'klassen': klassen}

hh = pd.read_parquet(P.daten('haushalte.parquet')); hh = hh[hh['typ'] != 'anstalt']
pe = pd.read_parquet(P.daten('personen.parquet'), columns=['haushalt', 'alter', 'gebaeude'])

# 2. Zensus-Gitter (DE)
N = STAEDTE / '_national' / 'DE'
if P.cfg.get('land') == 'DE' and (N / 'gitter_hh_typ.parquet').exists():
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 3035, always_xy=True).transform(g['lon'].to_numpy(), g['lat'].to_numpy())
    z = pd.Series((np.floor(y / 100).astype(np.int64) * 100) * 10_000_000 + np.floor(x / 100).astype(np.int64) * 100, index=g['id'])
    hz = hh.assign(zelle=z.reindex(hh['gebaeude']).to_numpy()); pz = pe.assign(zelle=z.reindex(pe['gebaeude']).to_numpy())
    kz = lambda t: t.assign(zelle=t['n'].astype(np.int64) * 10_000_000 + t['e'].astype(np.int64)).set_index('zelle')
    t = kz(pd.read_parquet(N / 'gitter_hh_typ.parquet'))
    m = pd.crosstab(hz['zelle'], hz['typ']); m['anz'] = m.sum(axis=1)
    mp = {'allein': 'EinpersHH_SingleHH', 'paar': 'Paare_ohneKind', 'paar_kinder': 'Paare_mitKind', 'alleinerziehend': 'Alleinerziehende',
          'mehrpersonen': 'MehrpersHHohneKernfam'}
    jj = m.join(t.drop(columns=['n', 'e']), how='inner'); jj = jj[(jj['anz'] >= 30) & (jj['insgesamt'] >= 30)]
    typen = {}
    for a, b_ in mp.items():
        if a not in jj: continue
        ok = jj[b_].notna(); sm, sz = jj[a] / jj['anz'], jj[b_].fillna(0) / jj['insgesamt']
        typen[a] = {'anteil_modell': round(float(sm.mean()), 3), 'anteil_zensus': round(float(sz[ok].mean()), 3),
                    'korrelation': round(float(np.corrcoef(sm[ok], sz[ok])[0, 1]), 2)}
    u = kz(pd.read_parquet(N / 'gitter_anteil_u18.parquet'))
    mu = pz.groupby('zelle')['alter'].agg(lambda a: (a < 18).mean() * 100); k = pz.groupby('zelle').size()
    ju = pd.concat([mu.rename('m'), k.rename('k')], axis=1).join(u[['anteil']], how='inner').dropna(); ju = ju[ju['k'] >= 50]
    out['zensus_zellen'] = {'quelle': 'Zensus 2022, 100-m-Gitter (Haushaltstypen, Anteil unter 18 Jahren)', 'zellen': len(jj), 'typen': typen,
                            'unter_18': {'zellen': len(ju), 'korrelation': round(float(np.corrcoef(ju['m'], ju['anteil'])[0, 1]), 2),
                                         'mittel_modell': round(float(ju['m'].mean()), 1), 'mittel_zensus': round(float(ju['anteil'].mean()), 1)},
                            'hinweis': 'Haushaltstypen und -größen der Zelle steuern die Verteilung; der Anteil unter 18 Jahren ist unabhängig'}

# 3. Stadtteile
bnd = [f for f in P.json('daten', 'boundaries.geojson')['features'] if f['properties'].get('kind') == 'stadtteil']
if bnd:
    st = gpd.GeoDataFrame({'st': [f['properties']['name'] for f in bnd]}, geometry=[shapely.geometry.shape(f['geometry']) for f in bnd], crs=4326)
    jst = gpd.sjoin(g[['id', 'geometry']].set_geometry(g.geometry.representative_point()), st, predicate='within').drop_duplicates('id').set_index('id')['st']
    h2 = hh.assign(st=jst.reindex(hh['gebaeude']).to_numpy()).dropna(subset=['st']); p2 = pe.assign(st=jst.reindex(pe['gebaeude']).to_numpy()).dropna(subset=['st'])
    SP = tomllib.load(open(P.pfad('stichproben.toml'), 'rb')).get('bevoelkerung', {}) if P.pfad('stichproben.toml').exists() else {}
    zeilen = []
    for n_, d in p2.groupby('st'):
        hd = h2[h2['st'] == n_]
        zeilen.append({'stadtteil': n_, 'personen': len(d), 'unter_15_prozent': round(float((d['alter'] < 15).mean() * 100), 1),
                       'einpersonen_prozent': round(float((hd['typ'] == 'allein').mean() * 100), 1),
                       'paare_mit_kindern_prozent': round(float((hd['typ'] == 'paar_kinder').mean() * 100), 1)})
    out['stadtteile'] = {'zeilen': sorted(zeilen, key=lambda r: r['unter_15_prozent']), 'vergleich': SP}
json.dump(out, open(P.daten('stichproben_bevoelkerung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk not in ('klassen', 'zeilen', 'typen')} for k, v in out.items()}, ensure_ascii=False))
