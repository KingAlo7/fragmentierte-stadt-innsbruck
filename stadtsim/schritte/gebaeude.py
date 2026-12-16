"""Gebäudebestand: Grundrisse mit Höhe, Geschoßen, Lage in den Inseln und OSM-Gebäudetyp.

Aufruf: python -m stadtsim.schritte.gebaeude <stadt>   ->  daten/gebaeude.parquet (GeoParquet, WGS 84)

Spalten: id, lon, lat (Bezugspunkt im Gebäude), flaeche_m2, hoehe_m, geschosse, bgf_m2, nutzung (Kategorie der Insel),
bauform (Wohn-Bauform der Insel), osm_typ (building=* des OSM-Gebäudes mit der größten Überdeckung, sonst leer),
adressen (Hausnummern der OSM-Gebäude und Adresspunkte im Grundriss), hoehe_quelle, quelle, geometry.

Der Grundriss stammt aus der Normierung (tiris, Overture oder OSM); OSM liefert nur den Typ und die Adressen.
"""
import json
import numpy as np
import geopandas as gpd
import pandas as pd
import shapely
from stadtsim.profil import aus_argv

P = aus_argv()
GH = P.par['geschosshoehe_m']

g = gpd.read_file(P.pfad('roh', 'norm', 'gebaeude.geojson'))
g = g[g.geometry.notna()].copy()
g['geometry'] = shapely.make_valid(g.geometry.values)
g = g[g.geometry.geom_type.isin(['Polygon', 'MultiPolygon'])].copy()
gm = g.to_crs(P.proj.epsg) if P.proj.epsg else None
g['flaeche_m2'] = (gm.geometry.area if gm is not None else g.geometry.area).round(1).to_numpy()
g = g[g['flaeche_m2'] >= 15].copy()
g['geschosse'] = np.maximum(1, np.round(g['hoehe_m'].fillna(0) / GH)).astype('int16')
g['bgf_m2'] = (g['flaeche_m2'] * g['geschosse']).round(0)


def insel_polygone(datei):
    zeilen = []
    for a in P.json('daten', datei):
        ringe = [[(lo, la) for la, lo in r] for r in a['rings']]
        zeilen.append({'cat': a['cat'], 'geometry': shapely.make_valid(shapely.Polygon(ringe[0], ringe[1:]))})
    return gpd.GeoDataFrame(zeilen, crs=4326) if zeilen else gpd.GeoDataFrame({'cat': []}, geometry=[], crs=4326)


# Nutzung und Bauform aus den Inseln (Bezugspunkt in der Insel)
pt = gpd.GeoDataFrame(geometry=g.geometry.representative_point(), crs=g.crs)
for datei, spalte in (('flaechen.json', 'nutzung'), ('flaechen_wohnen.json', 'bauform')):
    j = gpd.sjoin(pt, insel_polygone(datei), how='left', predicate='within')
    g[spalte] = j[~j.index.duplicated()]['cat'].reindex(g.index).fillna('').to_numpy()

# OSM-Gebäudetyp und Adressen
osm, adr = [], []
for e in P.json('roh', 'osm', 'bld.json')['elements']:
    t = e.get('tags', {}); geo = e.get('geometry') or []
    if len(geo) < 4: continue
    try: poly = shapely.make_valid(shapely.Polygon([(p['lon'], p['lat']) for p in geo]))
    except Exception: continue
    if poly.is_empty: continue
    osm.append({'osm_typ': t.get('building', 'yes'), 'geometry': poly})
    if t.get('addr:housenumber'):
        for nr in str(t['addr:housenumber']).replace(',', ';').split(';'):
            adr.append(poly.representative_point())
for e in P.json('roh', 'osm', 'poi.json')['elements']:
    t = e.get('tags', {})
    if t.get('addr:housenumber') and 'lat' in e: adr.append(shapely.Point(e['lon'], e['lat']))
osm = gpd.GeoDataFrame(osm, crs=4326)
g['osm_typ'] = ''
if len(osm):
    o = osm.to_crs(P.proj.epsg) if P.proj.epsg else osm
    gg = gpd.GeoDataFrame({'gi': np.arange(len(g))}, geometry=(gm.loc[g.index].geometry.values if gm is not None else g.geometry.values), crs=o.crs)
    j = gpd.sjoin(gg, o, how='inner', predicate='intersects')
    if len(j):
        ueber = shapely.area(shapely.intersection(gg.geometry.values[j['gi'].to_numpy()], o.geometry.values[j['index_right'].to_numpy()]))
        j = j.assign(ueber=ueber).sort_values('ueber', ascending=False)
        j = j[j['ueber'] > 0.3 * shapely.area(gg.geometry.values[j['gi'].to_numpy()])]   # mindestens 30 % des Grundrisses
        beste = j.drop_duplicates('gi')
        typ = np.full(len(g), '', dtype=object); typ[beste['gi'].to_numpy()] = beste['osm_typ'].to_numpy()
        g['osm_typ'] = typ
g['adressen'] = 0
if adr:
    a = gpd.GeoDataFrame(geometry=adr, crs=4326)
    j = gpd.sjoin(a, gpd.GeoDataFrame({'gi': np.arange(len(g))}, geometry=g.geometry.values, crs=4326), how='inner', predicate='within')
    n = j.groupby('gi').size()
    cnt = np.zeros(len(g), dtype='int16'); cnt[n.index.to_numpy()] = n.to_numpy(); g['adressen'] = cnt

g = g.reset_index(drop=True); g.insert(0, 'id', np.arange(len(g), dtype='int64'))
g['geometry'] = shapely.set_precision(shapely.make_valid(g.geometry.values), 1e-6, mode='pointwise')   # Koordinaten auf ~10 cm
rp = g.geometry.representative_point()   # Bezugspunkt im Gebäude, für den Kern ohne Geometrie-Bibliothek
g['lon'], g['lat'] = rp.x.round(6), rp.y.round(6)
spalten = ['id', 'lon', 'lat', 'flaeche_m2', 'hoehe_m', 'geschosse', 'bgf_m2', 'nutzung', 'bauform', 'osm_typ', 'adressen',
           'hoehe_quelle', 'quelle', 'geometry']
g[spalten].to_parquet(P.daten('gebaeude.parquet'), compression='zstd', index=False)
print(f"{len(g)} Gebäude, {int(g['bgf_m2'].sum())} m² BGF | OSM-Typ bekannt: {(g['osm_typ'] != '').mean():.0%}, "
      f"davon nicht 'yes': {((g['osm_typ'] != '') & (g['osm_typ'] != 'yes')).mean():.0%} | mit Adresse: {(g['adressen'] > 0).mean():.0%}")
