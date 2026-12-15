"""Stadtmodell exportieren: der Vertrag zwischen Datenpipeline, Simulationskern und App (Schema-Version 1).

Aufruf: python -m stadtsim.schritte.export <stadt>   ->  staedte/<stadt>/modell/

  modell.json           Schema-Version, Stadt, Gebiet, Ebenen (Datei, Art, Herkunft, Stufe), Gütetabelle, Kennzahlen
  gebaeude.parquet      GeoParquet (WGS 84): je Gebäude Fläche, Höhe, Geschoße, Bruttogeschoßfläche, Nutzung, Herkunft
                        -> Startzustand für den Simulationskern
  gebaeude.pmtiles      Vektorkacheln der Gebäude für die App (Zoom 13–16)
  widmung.pmtiles       Flächenwidmung als Vektorkacheln (falls vorhanden)
  inseln.geojson, wohnen.geojson, grenzen.geojson, barrieren.geojson
  heat.json, netz.json, zaehlstellen.json, erreichbarkeit.json   (wie bisher, für die Ansichten)

Die Nutzung je Gebäude ist vorerst die der Insel, in der es liegt (Kategorie und Bauform). Ab Phase B/C setzen
Wohnungen, Haushalte und Betriebe die tatsächliche Nutzung.
"""
import datetime, json, shutil, subprocess
import numpy as np
import geopandas as gpd
import shapely
from shapely.geometry import shape
from stadtsim.profil import aus_argv, WURZEL

SCHEMA = 1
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

# --- Gebäude ---
g = gpd.read_file(P.pfad('roh', 'norm', 'gebaeude.geojson'))
g = g[g.geometry.notna()].copy()
g['geometry'] = shapely.make_valid(g.geometry.values)
g = g[g.geometry.geom_type.isin(['Polygon', 'MultiPolygon'])].copy()
gm = g.to_crs(P.proj.epsg) if P.proj.epsg else None
g['flaeche_m2'] = (gm.geometry.area if gm is not None else g.geometry.area).round(1).to_numpy()
g = g[g['flaeche_m2'] >= 15].copy()
g['geschosse'] = np.maximum(1, np.round(g['hoehe_m'].fillna(0) / GH)).astype('int16')
g['bgf_m2'] = (g['flaeche_m2'] * g['geschosse']).round(0)
# Nutzung aus den Inseln (Mittelpunkt in der Insel)
pt = g.geometry.representative_point()
for datei, spalte in (('inseln.geojson', 'nutzung'), ('wohnen.geojson', 'bauform')):
    ins = gpd.read_file(Z / datei)[['cat', 'geometry']]
    j = gpd.sjoin(gpd.GeoDataFrame(geometry=pt, crs=g.crs), ins, how='left', predicate='within')
    g[spalte] = j[~j.index.duplicated()]['cat'].reindex(g.index).fillna('').to_numpy()
g = g.reset_index(drop=True); g.insert(0, 'id', np.arange(len(g), dtype='int64'))
g['geometry'] = shapely.set_precision(shapely.make_valid(g.geometry.values), 1e-6, mode='pointwise')   # Koordinaten auf ~10 cm
rp = g.geometry.representative_point()   # Bezugspunkt im Gebäude, für den Kern ohne Geometrie-Bibliothek
g['lon'], g['lat'] = rp.x.round(6), rp.y.round(6)
spalten = ['id', 'lon', 'lat', 'flaeche_m2', 'hoehe_m', 'geschosse', 'bgf_m2', 'nutzung', 'bauform', 'hoehe_quelle', 'quelle', 'geometry']
g[spalten].to_parquet(Z / 'gebaeude.parquet', compression='zstd', index=False)


def pmtiles(gdf, name, layer, minz, maxz):
    ziel = Z / name
    if ziel.exists(): ziel.unlink()
    gdf.to_crs(4326).to_file(ziel, driver='PMTiles', layer=layer, engine='pyogrio',
                            layer_options={'MINZOOM': minz, 'MAXZOOM': maxz},
                            dataset_options={'NAME': layer, 'MINZOOM': minz, 'MAXZOOM': maxz})   # Zoombereich der Datei (GDAL-Vorgabe wäre 0–5)


pmtiles(g[['id', 'hoehe_m', 'geschosse', 'nutzung', 'bauform', 'hoehe_quelle', 'geometry']], 'gebaeude.pmtiles', 'gebaeude', 13, 16)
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
for quelle, ziel in (('lines.geojson', 'barrieren.geojson'), ('heat.json', 'heat.json'),
                     ('netz.json', 'netz.json'), ('traffic.json', 'zaehlstellen.json'), ('erreichbarkeit.json', 'erreichbarkeit.json')):
    if D(quelle).exists(): shutil.copyfile(D(quelle), Z / ziel)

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
if (Z / 'widmung.pmtiles').exists():
    ebenen.append({'id': 'widmung', 'datei': 'widmung.pmtiles', 'art': 'pmtiles', 'layer': 'widmung', 'titel': 'Flächenwidmung', 'quelle': 'amtlich', 'stufe': 'A'})
if (Z / 'zaehlstellen.json').exists():
    ebenen.append({'id': 'zaehlstellen', 'datei': 'zaehlstellen.json', 'art': 'json', 'titel': 'Verkehrszählstellen', 'quelle': 'Land Tirol, ASFINAG', 'stufe': 'A'})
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
        'kennzahlen': {'gebaeude': len(g), 'inseln': n_inseln, 'wohn_teilflaechen': n_wohnen,
                       'bgf_m2': int(g['bgf_m2'].sum()), 'anteil_hoehe_gemessen': round(float((g['hoehe_quelle'] == 'gemessen').mean()), 3)}}
json.dump(meta, open(Z / 'modell.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
# Liste aller Städte mit Modell (für die App, auch statisch auf GitHub Pages)
liste = []
for mj in sorted(WURZEL.glob('staedte/*/modell/modell.json')):
    x = json.load(open(mj, encoding='utf8'))
    liste.append({'id': x['id'], 'name': x['name'], 'land': x.get('land', ''), 'mitte': x['mitte']})
json.dump(liste, open(WURZEL / 'staedte' / 'index.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
groesse = sum(f.stat().st_size for f in Z.iterdir()) / 1e6
print(f"modell/ {len(list(Z.iterdir()))} Dateien, {groesse:.1f} MB | {len(g)} Gebäude, {n_inseln} Inseln")
