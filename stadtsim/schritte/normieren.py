"""Datenadapter: Landnutzung und Gebäude aus der besten verfügbaren Quelle in ein einheitliches Format.

Aufruf: python -m stadtsim.schritte.normieren <stadt> landnutzung|gebaeude
  ->  roh/norm/landnutzung.geojson   Eigenschaften: kat, klasse, quelle
      roh/norm/gebaeude.geojson      Eigenschaften: hoehe_m, geschosse, hoehe_quelle, quelle
      daten/herkunft.json            welche Quelle je Ebene verwendet wurde, mit Kennzahlen

Die Quellen stehen im Stadtprofil in Vorrang-Reihenfolge (quellen.landnutzung, quellen.gebaeude). Verwendet wird die
erste, deren Rohdaten vorhanden sind bzw. die für die Region gilt:
  landnutzung: tiris_realnutzung (Tirol, amtlich) -> osm (Baublöcke aus dem OSM-Straßennetz, global)
  gebaeude:    tiris_gebaeude (Tirol, Höhe aus Laserscan) -> overture (global, Höhe wo bekannt) -> osm
Fehlt die Höhe eines Gebäudes, wird die Geschoßzahl aus der Grundfläche geschätzt (gebaeude.geschosse_schaetzung);
hoehe_quelle hält fest, ob gemessen, aus Geschoßangaben oder geschätzt.
"""
import json, sys
from collections import Counter
from stadtsim.profil import aus_argv

P = aus_argv()
art = sys.argv[2]
Q = P['quellen']
ziel = P.pfad('roh', 'norm', art + '.geojson'); ziel.parent.mkdir(parents=True, exist_ok=True)


def schreiben(feats, quelle, kennzahlen):
    json.dump({'type': 'FeatureCollection', 'features': feats}, open(ziel, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    hk = P.daten('herkunft.json')
    h = json.load(open(hk, encoding='utf8')) if hk.exists() else {}
    h[art] = {'quelle': quelle, **kennzahlen}
    json.dump(h, open(hk, 'w', encoding='utf8'), ensure_ascii=False, indent=1, sort_keys=True)
    print(art, '<-', quelle, kennzahlen)


def verfuegbar(q):
    if q == 'tiris_realnutzung': return P['region'] == 'AT-7' and P.tiris('landnutzung').exists()
    if q == 'tiris_gebaeude': return P['region'] == 'AT-7' and P.tiris('gebaeude').exists()
    if q in ('osm', 'overture'): return True
    return False


wahl = next((q for q in Q[art] if verfuegbar(q)), None)
if wahl is None: raise SystemExit(f'keine Quelle für {art} verfügbar: {Q[art]}')

# ---------------- Landnutzung ----------------
if art == 'landnutzung' and wahl == 'tiris_realnutzung':
    KL = P['landnutzung']['klassen']
    feats, unbekannt = [], Counter()
    for f in P.json('roh', 'tiris', 'landnutzung.geojson')['features']:
        k = f['properties'].get('KLASSE')
        if k not in KL: unbekannt[k] += 1; continue
        if not KL[k]: continue
        feats.append({'type': 'Feature', 'geometry': f['geometry'], 'properties': {'kat': KL[k], 'klasse': k, 'quelle': 'tiris'}})
    schreiben(feats, 'tiris Realnutzungskartierung (Land Tirol, amtlich, M 1:1000)',
              {'stufe': 'A (lokal, amtlich)', 'flaechen': len(feats), 'unbekannte_klassen': dict(unbekannt)})

elif art == 'landnutzung' and wahl == 'osm':
    from stadtsim.osm_bloecke import bloecke_aus_osm
    feats, kz = bloecke_aus_osm(P)
    schreiben(feats, 'OpenStreetMap: Baublöcke aus dem Straßennetz, Nutzung aus landuse/leisure/Gebäuden',
              {'stufe': 'C (global)', **kz})

# ---------------- Gebäude ----------------
else:
    import shapely
    from shapely.geometry import shape, mapping
    S = P.cfg['gebaeude']['geschosse_schaetzung']           # [[bis_m2, Geschoße], ...]
    GH = P.par['geschosshoehe_m']

    def schaetzen(flaeche_m2):
        return next(g for bis, g in S if flaeche_m2 < bis)

    def eintrag(geom, hoehe, geschosse, quelle):
        if hoehe: hq = 'gemessen'
        elif geschosse: hq = 'geschosse'; hoehe = geschosse * GH
        else:
            hq = 'geschaetzt'
            geschosse = schaetzen(P.proj.zu_m(shape(geom)).area)
            hoehe = geschosse * GH
        return {'type': 'Feature', 'geometry': geom,
                'properties': {'hoehe_m': round(float(hoehe), 2), 'geschosse': geschosse, 'hoehe_quelle': hq, 'quelle': quelle}}

    feats = []
    if wahl == 'tiris_gebaeude':
        for f in P.json('roh', 'tiris', 'gebaeude.geojson')['features']:
            pr = f['properties']
            h = pr.get('GEB_HOEHE_MEDIAN') or pr.get('GEB_HOEHE_MAX')
            # Wie bisher: ohne Höhe zählt das Gebäude als eingeschoßig (Höhe 0); keine Schätzung, damit Innsbruck gleich bleibt
            feats.append({'type': 'Feature', 'geometry': f['geometry'],
                          'properties': {'hoehe_m': float(h) if h else 0.0, 'geschosse': None,
                                         'hoehe_quelle': 'gemessen' if h else 'fehlt', 'quelle': 'tiris'}})
        name, stufe = 'tiris Gebäude (Land Tirol, Höhe aus Laserscan)', 'A (lokal, amtlich)'
    elif wahl == 'overture':
        import os, pyarrow.fs as pafs, pyarrow.dataset as ds, pyarrow.compute as pc
        rel = Q['overture_release']
        s, w, n, e = P.bbox
        px = os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
        s3 = pafs.S3FileSystem(anonymous=True, region='us-west-2', proxy_options=px)
        d = ds.dataset(f'overturemaps-us-west-2/release/{rel}/theme=buildings/type=building/', filesystem=s3, format='parquet')
        b = lambda k: pc.field(('bbox', k))
        tab = d.to_table(filter=(b('xmin') > w) & (b('xmax') < e) & (b('ymin') > s) & (b('ymax') < n),
                         columns=['id', 'geometry', 'height', 'num_floors', 'sources'])
        for gb, h, nf, src in zip(tab['geometry'].to_pylist(), tab['height'].to_pylist(), tab['num_floors'].to_pylist(), tab['sources'].to_pylist()):
            g = shapely.from_wkb(gb)
            if g.geom_type not in ('Polygon', 'MultiPolygon'): continue
            herk = src[0]['dataset'] if src else 'Overture'
            feats.append(eintrag(mapping(g), h, nf, 'Overture/' + herk))
        name, stufe = f'Overture Maps Buildings, Release {rel}', 'C (global)'
    else:  # osm
        for el in P.json('roh', 'osm', 'bld.json')['elements']:
            t = el.get('tags', {}); g = el['geometry']
            if len(g) < 4: continue
            try: h = float(str(t.get('height', '')).replace('m', '').split(';')[0])
            except ValueError: h = None
            try: lv = float(str(t.get('building:levels', '')).split(';')[0])
            except ValueError: lv = None
            feats.append(eintrag({'type': 'Polygon', 'coordinates': [[[p['lon'], p['lat']] for p in g]]}, h, lv, 'OSM'))
        name, stufe = 'OpenStreetMap-Gebäude', 'C (global)'
    hq = Counter(f['properties']['hoehe_quelle'] for f in feats)
    schreiben(feats, name, {'stufe': stufe, 'gebaeude': len(feats), 'hoehe': dict(hq),
                            'anteil_hoehe_bekannt': round((hq['gemessen'] + hq['geschosse']) / max(len(feats), 1), 3)})
