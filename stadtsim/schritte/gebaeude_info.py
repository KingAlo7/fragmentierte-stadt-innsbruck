"""Gebäude: Adresse und Nutzungen (Mischnutzung) für Karte und Inspektor.

Aufruf: python -m stadtsim.schritte.gebaeude_info <stadt>   ->  daten/gebaeude_info.parquet
    id, adresse, adresse_quelle (osm | nahe | ''), nutzungen (Text mit ' · ', nach Fläche geordnet), gruppen (Gruppen mit Anteil,
    "wohnen:0.7;handel:0.3"), gruppe_nw (Hauptgruppe der Nichtwohnnutzung), anteil_wohnen, kategorie (feinste Hauptnutzung)

Adresse: OSM-Adresspunkte (Gebäude mit Hausnummer, Adressknoten) im Grundriss, sonst der nächste bis [gebaeude].adresse_m;
ohne Adresse "nahe <Straße>" (nächste benannte Straße des Netzes). Nutzungen: Wohnen nach Wohnanteil der Fläche; jeder Betrieb
im Gebäude mit seiner Kategorie (Betriebsart, Schularten aus dem Namen fein unterschieden: HTL, HAK, HLW …) und Anteil nach
Arbeitsplätzen; Gebäude auf Schul-, Hochschul-, Kindergarten- und Klinikgelände erben die Kategorie der Einrichtung auf dem
Gelände. Kategorien und Gruppen: vorgaben/gebaeude.toml.
"""
import json, re, tomllib
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd, shapely
from stadtsim.profil import aus_argv

P = aus_argv()
G = tomllib.load(open(Path(__file__).resolve().parent.parent / 'vorgaben' / 'gebaeude.toml', 'rb'))

g = gpd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat', 'flaeche_m2', 'geschosse', 'bgf_m2', 'geometry'])
gw = pd.read_parquet(P.daten('gebaeude_wohnen.parquet'), columns=['id', 'wohnanteil', 'wohnungen', 'einwohner'])
g = g.merge(gw, on='id', how='left').fillna({'wohnanteil': 0, 'wohnungen': 0, 'einwohner': 0})
gm = g.to_crs(P.proj.epsg)

# --- Adressen --------------------------------------------------------------------------------------------------------------
pk, txt = [], []
for datei in ('bld', 'poi'):
    for e in P.json('roh', 'osm', datei + '.json')['elements']:
        t = e.get('tags', {})
        nr = t.get('addr:housenumber'); strasse = t.get('addr:street') or t.get('addr:place')
        if not nr or not strasse: continue
        if 'lat' in e: pt = (e['lon'], e['lat'])
        elif e.get('geometry'): geo = e['geometry']; pt = (float(np.mean([p['lon'] for p in geo])), float(np.mean([p['lat'] for p in geo])))
        else: continue
        norm = lambda x: ' '.join(str(x).split())   # auch geschützte Leerzeichen u. Ä.
        pk.append(pt); txt.append((norm(strasse), norm(nr)))
adresse = np.full(len(g), '', dtype=object); quelle = np.full(len(g), '', dtype=object)
if pk:
    a = gpd.GeoDataFrame({'strasse': [x[0] for x in txt], 'nr': [x[1] for x in txt]}, geometry=gpd.points_from_xy(*zip(*pk)), crs=4326).to_crs(P.proj.epsg)
    a = a.drop_duplicates(['strasse', 'nr', 'geometry'])
    j = gpd.sjoin(a, gm[['geometry']].reset_index(names='gi'), how='left', predicate='within')
    j = j[~j.index.duplicated()]   # Punkt in sich überlappenden Grundrissen: erstes Gebäude
    ohne = j['gi'].isna()
    if ohne.any():   # Adresspunkte knapp außerhalb (z. B. Eingang): nächstes Gebäude bis adresse_m
        nn = gpd.sjoin_nearest(a[ohne.to_numpy()], gm[['geometry']].reset_index(names='gi'), how='left', max_distance=G['adresse_m'])
        j.loc[ohne, 'gi'] = nn.groupby(level=0)['gi'].first().reindex(j.index[ohne]).to_numpy()
    j = j.dropna(subset=['gi'])
    def nr_schluessel(n):
        m = re.match(r'(\d+)', n); return (int(m.group(1)) if m else 10 ** 6, n)
    def nummern(nrs):
        """Hausnummern kompakt: reine Nummern und Bereiche (29, 29-35, 31) zu einem Bereich (29–35); Bereiche mit
        Buchstaben (47-47a) bleiben stehen, darin liegende Einzelnummern fallen weg."""
        zahl, rest, spannen = [], [], []
        for n in nrs:
            m = re.fullmatch(r'(\d+)\s*[-–]\s*(\d+)|(\d+)', n)
            if m: zahl += [int(m.group(1)), int(m.group(2))] if m.group(1) else [int(m.group(3))]; continue
            m = re.fullmatch(r'(\d+)[a-z]?\s*[-–]\s*(\d+)[a-z]?', n, re.I)
            if m: spannen.append((int(m.group(1)), int(m.group(2)))); rest.append(n.replace('-', '–'))
            else: rest.append(n)
        zahl = [x for x in zahl if not any(lo <= x <= hi for lo, hi in spannen)]
        out = []
        if zahl:
            lo, hi = min(zahl), max(zahl)
            out.append(str(lo) if lo == hi else f'{lo}–{hi}' if hi - lo <= 20 else ', '.join(map(str, sorted(set(zahl))[:3])))
        return sorted(out + rest, key=nr_schluessel)
    for gi, d in j.groupby('gi'):
        teile = []
        for strasse, dd in d.groupby('strasse', sort=False):
            einzeln = {x.strip() for n in dd['nr'] for x in re.split(r'[;,]', n) if x.strip()}   # "8,10", "58;60"
            nrs = nummern(sorted(einzeln, key=nr_schluessel))
            teile.append(f"{strasse} {', '.join(nrs[:4])}{' …' if len(nrs) > 4 else ''}")
        adresse[int(gi)] = ' / '.join(teile[:2]); quelle[int(gi)] = 'osm'
# ohne Adresse: nächste benannte Straße
L = pd.read_parquet(P.daten('strassen_links.parquet'), columns=['name', 'klasse', 'lon', 'lat'])
L = L[L['name'].fillna('') != '']
linien = gpd.GeoDataFrame({'name': L['name'].to_numpy()}, geometry=[shapely.LineString(np.column_stack([lo, la])) for lo, la in zip(L['lon'], L['lat'])], crs=4326).to_crs(P.proj.epsg)
leer = np.flatnonzero(adresse == '')
if len(leer) and len(linien):
    pts = gpd.GeoDataFrame({'gi': leer}, geometry=shapely.point_on_surface(gm.geometry.values[leer]), crs=gm.crs)
    nn = gpd.sjoin_nearest(pts, linien, how='left', max_distance=G['strasse_m']).drop_duplicates('gi')
    for gi, n in zip(nn['gi'], nn['name']):
        if isinstance(n, str) and n: adresse[gi] = f'nahe {n}'; quelle[gi] = 'nahe'

# --- Nutzungen ---------------------------------------------------------------------------------------------------------------
b = pd.read_parquet(P.daten('betriebe.parquet'), columns=['id', 'gebaeude', 'lon', 'lat', 'typ', 'name', 'arbeitsplaetze', 'branche'])
KAT = G['kategorien']          # Betriebsart -> [Kategorie, Gruppe]
FEIN = G['schulen_fein']       # Muster im Namen -> Kategorie (für berufsbildende höhere Schulen u. a.)


def kategorie(typ, name):
    k, gr = KAT[typ]
    if typ in G['fein_fuer'] and isinstance(name, str):
        for muster, kk in FEIN:
            if re.search(muster, name, re.I): return kk, gr
    return k, gr


def gruppe_branche(branche):
    return G['branche_gruppe'].get(branche, 'dienst')


kat = [kategorie(t, n) if t in KAT else (t.replace('Betrieb ohne OSM-Eintrag', G['ohne_osm'].get(br, 'Betrieb')), gruppe_branche(br))
       for t, n, br in zip(b['typ'], b['name'], b['branche'])]
b['kategorie'] = [k for k, _ in kat]; b['gruppe'] = [x for _, x in kat]
# Gelände: Gebäude auf dem Gelände einer Einrichtung (Schule, Hochschule, Kindergarten, Klinik) ohne eigenen Betrieb
gelaende = []
for e in P.json('roh', 'osm', 'lu.json')['elements']:
    t = e.get('tags', {})
    if t.get('amenity') in G['gelaende'] or t.get('landuse') == 'education':
        geo = e.get('geometry') or []
        if len(geo) >= 4:
            try: gelaende.append(shapely.make_valid(shapely.Polygon([(p['lon'], p['lat']) for p in geo])))
            except Exception: pass
geb_kat = {}
if gelaende:
    gf = gpd.GeoDataFrame({'gid': np.arange(len(gelaende))}, geometry=gelaende, crs=4326).to_crs(P.proj.epsg)
    bp = gpd.GeoDataFrame(b[['kategorie', 'gruppe', 'arbeitsplaetze']], geometry=gpd.points_from_xy(b['lon'], b['lat']), crs=4326).to_crs(P.proj.epsg)
    jb = gpd.sjoin(bp[bp['gruppe'].isin(G['gelaende_gruppen'])], gf, predicate='within')
    haupt = jb.sort_values('arbeitsplaetze', ascending=False).drop_duplicates('gid').set_index('gid')
    jg = gpd.sjoin(gpd.GeoDataFrame({'gi': np.arange(len(g))}, geometry=gm.geometry.representative_point(), crs=gm.crs), gf, predicate='within')
    for gi, gid in zip(jg['gi'], jg['gid']):
        if gid in haupt.index: geb_kat[gi] = (haupt.at[gid, 'kategorie'], haupt.at[gid, 'gruppe'])

ap_je = b.groupby('gebaeude')
nutzungen = np.full(len(g), '', dtype=object); gruppen = np.full(len(g), '', dtype=object)
gruppe_nw = np.full(len(g), '', dtype=object); kategorie_h = np.full(len(g), '', dtype=object)
idpos = pd.Series(np.arange(len(g)), index=g['id'])
betriebe_im = {int(k): d for k, d in ap_je}
# Fläche der Betriebe im Gebäude: Arbeitsplätze × m² je Arbeitsplatz, Läden, Lokale und Praxen mindestens das Erdgeschoss.
# Der Wohnanteil der Wohnungsschätzung lässt Erdgeschoßläden in Wohnhäusern sonst unsichtbar.
ap_flaeche = (b['arbeitsplaetze'] * G['m2_je_arbeitsplatz']).groupby(b['gebaeude']).sum()
eg = b[b['gruppe'].isin(G['erdgeschoss_gruppen'])].groupby('gebaeude').size()
bgf = g['bgf_m2'].to_numpy(float).clip(min=1); gid_all = g['id'].to_numpy()
nw_betriebe = (ap_flaeche.reindex(gid_all).fillna(0).to_numpy() / bgf).clip(0, 1)
nw_eg = np.where(eg.reindex(gid_all).fillna(0).to_numpy() > 0, 1 / g['geschosse'].to_numpy(float).clip(min=1), 0)
wa = np.minimum(g['wohnanteil'].to_numpy(float), 1 - np.maximum(nw_betriebe, nw_eg))
wa = np.where(g['wohnanteil'].to_numpy(float) > 0, wa.clip(min=0), 0)
for gi in range(len(g)):
    gid = int(g['id'].iat[gi])
    teile = []   # (Kategorie, Gruppe, Gewicht)
    if wa[gi] > 0: teile.append(('Wohnen', 'wohnen', wa[gi]))
    d = betriebe_im.get(gid)
    nw = 1 - wa[gi]
    if d is not None and len(d):
        w = d.groupby(['kategorie', 'gruppe'])['arbeitsplaetze'].sum()
        for (k, gr), v in w.sort_values(ascending=False).items(): teile.append((k, gr, nw * v / w.sum()))
    elif gi in geb_kat and nw > 0:
        teile.append((geb_kat[gi][0], geb_kat[gi][1], nw))
    elif nw > 0.5 and not teile:
        continue
    if not teile: continue
    teile.sort(key=lambda x: -x[2])
    nutzungen[gi] = ' · '.join(f"{k}{' ' + str(round(100 * v)) + ' %' if k == 'Wohnen' and v < 0.995 else ''}" for k, _, v in teile[:6])
    gsum = {}
    for _, gr, v in teile: gsum[gr] = gsum.get(gr, 0) + v
    gruppen[gi] = ';'.join(f'{gr}:{v:.2f}' for gr, v in sorted(gsum.items(), key=lambda x: -x[1]))
    nwg = [(gr, v) for gr, v in gsum.items() if gr != 'wohnen']
    if nwg: gruppe_nw[gi] = max(nwg, key=lambda x: x[1])[0]
    kategorie_h[gi] = teile[0][0]

out = pd.DataFrame({'id': g['id'], 'adresse': adresse, 'adresse_quelle': quelle, 'nutzungen': nutzungen, 'gruppen': gruppen,
                    'gruppe_nw': gruppe_nw, 'anteil_wohnen': wa.round(3), 'kategorie': kategorie_h})
out.to_parquet(P.daten('gebaeude_info.parquet'), index=False)
gemischt = (out['anteil_wohnen'] > 0) & (out['gruppe_nw'] != '')
print(f"Gebäude: {len(out)} | Adresse aus OSM {(quelle == 'osm').mean():.0%}, nahe Straße {(quelle == 'nahe').mean():.0%} | "
      f"mit Nutzung {(out['nutzungen'] != '').mean():.0%}, gemischt (Wohnen und anderes) {int(gemischt.sum())} | Gelände {len(geb_kat)} Gebäude")
