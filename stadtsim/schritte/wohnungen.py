"""Wohnungen und Einwohner je Gebäude.

Aufruf: python -m stadtsim.schritte.wohnungen <stadt>
    -> daten/gebaeude_wohnen.parquet   je Gebäude (id wie daten/gebaeude.parquet): Rasterzelle, Wohnanteil,
                                        Wohn-BGF, Wohnungen, Einwohner, Art der Zuordnung
    -> daten/wohnungen_pruefung.json   Summen und Vergleich mit amtlichen Zahlen

Verfahren (Plan 4.2, "dasymetrische Verteilung"):
1. Wohnanteil je Gebäude aus dem OSM-Gebäudetyp (Gebäude auf Schul-, Hochschul- und Klinikgeländen: 0) (Wohngebäude 1, Neben- und Nichtwohngebäude 0); bei unbekanntem
   Typ aus der Nutzung der Insel ([wohnen.wohnanteil_nach_nutzung]). In Mischgebieten bleibt das Erdgeschoß Gewerbe.
   Wohn-BGF = BGF × Wohnanteil; Grundrisse unter [wohnen].min_grundriss_m2 tragen keine Wohnungen.
2. Wohnungen je 100-m-Zelle: DE aus dem Zensus-Gitter (Stufe A); AT aus den Einwohnern der Zelle über
   Haushalte/Einwohner der Gemeinde und Wohnungen/Wohnungen mit Hauptwohnsitz des Bezirks (Stufe B).
3. In der Zelle werden Wohnungen und Einwohner nach Wohn-BGF auf die Gebäude verteilt (größter Rest, ganzzahlig).
   Zellen ohne Wohngebäude geben an die übrigen Gebäude der Zelle ab (außer Nebengebäuden), sonst an das nächste
   Wohngebäude im Umkreis von [wohnen].nachbar_max_m.
"""
import json
import numpy as np, pandas as pd, pyarrow.parquet as pq
from pyproj import Transformer
from scipy.spatial import cKDTree
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
W = P.cfg['wohnen']
g = pd.read_parquet(P.daten('gebaeude.parquet'), columns=['id', 'lon', 'lat', 'flaeche_m2', 'geschosse', 'bgf_m2', 'nutzung', 'osm_typ', 'adressen'])
r = pq.read_table(P.daten('bevoelkerung_raster.parquet')).to_pandas()
gem = json.load(open(P.daten('bevoelkerung_gemeinden.json'), encoding='utf8'))['gemeinden']

# --- 1. Wohnanteil ----------------------------------------------------------------------------------------
typ = g['osm_typ'].fillna('')
anteil = g['nutzung'].map(W['wohnanteil_nach_nutzung']).fillna(W['wohnanteil_nach_nutzung'].get('', 0.8)).to_numpy(float).copy()
ist_wohn = typ.isin(W['typen_wohnen']).to_numpy()
ist_nicht = typ.isin(W['typen_nicht_wohnen'] + W['typen_neben']).to_numpy()
ist_neben = typ.isin(W['typen_neben']).to_numpy()
anteil[ist_wohn] = 1.0
anteil[ist_nicht] = 0.0
gemischt = g['nutzung'].isin(W['erdgeschoss_gewerbe_in']).to_numpy() & (g['geschosse'].to_numpy() >= 2)
anteil[gemischt & ist_wohn] = 1 - 1 / g['geschosse'].to_numpy()[gemischt & ist_wohn]
anteil[(g['flaeche_m2'].to_numpy() < W['min_grundriss_m2']) & ~ist_wohn] = 0.0
# Gebäude auf Schul-, Hochschul- und Klinikgeländen (OSM-Landnutzung) wohnen nicht, außer sie sind als Wohnhaus/Heim getaggt
import shapely
gel = []
for e in P.json('roh', 'osm', 'lu.json')['elements']:
    t = e.get('tags', {})
    if t.get('amenity') in ('school', 'university', 'college', 'hospital') or t.get('landuse') == 'education':
        try: gel.append(shapely.make_valid(shapely.Polygon([(q['lon'], q['lat']) for q in e['geometry']])))
        except Exception: pass
if gel:
    baum_gel = shapely.STRtree(gel)
    pts = shapely.points(g['lon'].to_numpy(), g['lat'].to_numpy())
    auf = np.zeros(len(g), bool); auf[np.unique(baum_gel.query(pts, predicate='within')[0])] = True
    anteil[auf & ~ist_wohn] = 0.0
wbgf = g['bgf_m2'].to_numpy() * anteil
# Einfamilienhaus-Kandidaten: als Haus getaggt oder klein und niedrig (nicht als Mehrfamilienhaus getaggt)
efh = (typ.isin(W['typen_einfamilienhaus']).to_numpy()
       | ((wbgf > 0) & (wbgf < W['efh_max_wohn_bgf_m2']) & (g['geschosse'].to_numpy() <= 2) & ~typ.isin(['apartments', 'dormitory']).to_numpy()))

# Rasterzelle je Gebäude
zu_laea = Transformer.from_crs(4326, 3035, always_xy=True)
x, y = zu_laea.transform(g['lon'].to_numpy(), g['lat'].to_numpy())
zn = (np.floor(y / 100) * 100).astype(np.int64); ze = (np.floor(x / 100) * 100).astype(np.int64)
zkey = zn * 10_000_000 + ze

# --- 2. Wohnungen je Zelle --------------------------------------------------------------------------------
r = r[r['gemeinde'].notna()].copy()
r['key'] = r['n'].astype(np.int64) * 10_000_000 + r['e'].astype(np.int64)
whg = np.full(len(r), np.nan)
herkunft = np.full(len(r), '', dtype=object)
if 'whg_typ_insgesamt' in r:
    for sp in ('whg_typ_insgesamt', 'wohnungen', 'geb_whg_insgesamt'):   # Gebäudezahl nur als letzter Rückfall (Untergrenze)
        if sp not in r: continue
        m = np.isnan(whg) & r[sp].notna().to_numpy() & (r['land'] == 'DE').to_numpy()
        whg[m] = r[sp].to_numpy(float)[m]; herkunft[m] = 'zensus:' + sp
# AT und gesperrte DE-Zellen: aus Einwohnern
quote = {}
if (r['land'] == 'AT').any():
    wb = pd.read_parquet(STAEDTE / '_national' / 'AT' / 'wohnungen_bezirk.parquet')
    wb = wb[wb['jahr'] == wb['jahr'].max()].set_index('bezirk')
for nm, d in gem.items():
    hh = d.get('haushalte') or {}
    hpe = hh['anzahl'] / d['einwohner'] if hh.get('anzahl') else 1 / W['haushaltsgroesse_ersatz']
    if d['land'] == 'AT':
        bz = d['gkz'][:3] if d['gkz'][:1] != '9' else d['gkz'][:5]
        z = wb.loc[bz] if bz in wb.index else None
        wph = z['gesamt'] / z['mit_hws'] if z is not None else W['wohnungen_je_hauptwohnsitz_ersatz']
    else:
        wph = W['wohnungen_je_hauptwohnsitz_ersatz']
    quote[nm] = (hpe, wph)
fehlt = np.isnan(whg)
q = np.array([quote.get(n, (1 / W['haushaltsgroesse_ersatz'], W['wohnungen_je_hauptwohnsitz_ersatz'])) for n in r['gemeinde']])
whg[fehlt] = r['einwohner'].to_numpy(float)[fehlt] * q[fehlt, 0] * q[fehlt, 1]
herkunft[fehlt] = np.where(r['land'].to_numpy()[fehlt] == 'AT', 'at:einwohner*hh*gwz', 'ersatz:einwohner')
r['wohnungen_soll'] = whg; r['herkunft'] = herkunft


# --- 3. Verteilung auf Gebäude ----------------------------------------------------------------------------
def ganzzahlig(soll, gewicht):
    """soll (float) nach gewicht ganzzahlig verteilen (größter Rest)."""
    n = int(round(soll))
    if n <= 0 or gewicht.sum() <= 0: return np.zeros(len(gewicht), int)
    a = gewicht / gewicht.sum() * n; b = np.floor(a).astype(int)
    rest = n - b.sum()
    if rest > 0: b[np.argsort(-(a - b))[:rest]] += 1
    return b


KL = [('geb_whg_1_wohnung', 1, 1), ('geb_whg_2_wohnungen', 2, 2), ('geb_whg_3bis6_wohnungen', 3, 6),
      ('geb_whg_7bis12_wohnungen', 7, 12), ('geb_whg_13undmehr_wohnungen', 13, 10_000)]
klassen_zelle = (np.column_stack([r[c].fillna(0).to_numpy(int) if c in r else np.zeros(len(r), int) for c, _, _ in KL])
                 if 'geb_whg_insgesamt' in r else None)
geb_zelle = r['geb_whg_insgesamt'].to_numpy(float) if 'geb_whg_insgesamt' in r else np.full(len(r), np.nan)


def nach_klassen(soll, gew, sicher, kl, gesamt):
    """DE: Zensus-Gebäude nach Wohnungszahl der Zelle nachbilden. Die gesamt Gebäude mit der größten Wohn-BGF
    (Adresse/Wohn-Tag zuerst) tragen Wohnungen; kleinere Gebäude bekommen die kleineren Klassen."""
    d = np.zeros(len(gew), int)
    rang = np.lexsort((-gew, ~sicher))[: int(gesamt)]
    rang = rang[gew[rang] > 0]
    if not len(rang): return None
    rang = rang[np.argsort(gew[rang])]   # aufsteigend nach Fläche
    # Gebäude, deren Klasse gesperrt ist, bilden eine eigene Gruppe ohne feste Grenzen (1 bis beliebig)
    kl = list(kl) + [max(0, len(rang) - int(kl.sum()))]
    i = 0; mehr = []
    for (c, lo, hi), k in zip(KL + [('gesperrt', 1, 10_000)], kl):
        sel = rang[i:i + k]; i += k
        if hi <= 2: d[sel] = lo
        else: mehr.append((sel, lo, hi))
    rest = int(round(soll)) - d.sum()
    alle = np.concatenate([m[0] for m in mehr]) if mehr else np.array([], int)
    if len(alle):
        d[alle] = ganzzahlig(max(rest, 0), gew[alle])
        for sel, lo, hi in mehr: d[sel] = np.clip(d[sel], lo, hi)
        rest = int(round(soll)) - d.sum()
        if rest > 0:   # nach dem Kappen fehlende Wohnungen: in Gebäude mit Spielraum innerhalb ihrer Klasse
            platz = np.zeros(len(gew), int)
            for sel, lo, hi in mehr: platz[sel] = hi - d[sel]
            dazu = np.minimum(ganzzahlig(rest, np.where(platz > 0, gew, 0)), platz)
            d += dazu; rest -= dazu.sum()
    # übrige Wohnungen (u. a. in Nichtwohngebäuden, Zensus "anderer Gebäudetyp"): in die Mehrfamilienhäuser der Zelle,
    # auch über die Klassengrenze, damit Gebäudezahl und Wohnungssumme stimmen; sonst auf die übrigen Gebäude
    if rest > 0:
        ziel = alle if len(alle) else np.flatnonzero((d == 0) & (gew > 0))
        if not len(ziel): ziel = np.flatnonzero(gew > 0)
        d[ziel] += ganzzahlig(rest, gew[ziel])
    elif rest < 0 and len(alle):   # Untergrenzen der Klassen haben mehr ergeben: bei Gebäuden über ihrer Untergrenze abziehen
        lo_v = np.zeros(len(gew), int)
        for sel, lo, hi in mehr: lo_v[sel] = lo
        ueber = np.maximum(d - lo_v, 0); ueber[np.setdiff1d(np.arange(len(gew)), alle)] = 0
        if ueber.sum(): d -= np.minimum(ganzzahlig(min(-rest, ueber.sum()), ueber.astype(float)), ueber)
    return d


wohnungen = np.zeros(len(g), int); einwohner = np.zeros(len(g), int)
art = np.full(len(g), '', dtype=object)
idx = pd.Series(np.arange(len(g))).groupby(zkey).apply(lambda s: s.to_numpy()).to_dict()
wohn_pos = np.flatnonzero(wbgf > 0)
baum = cKDTree(np.column_stack([x[wohn_pos], y[wohn_pos]]))
ohne = 0; verloren = 0
for zi, (key, soll, ew, nm) in enumerate(zip(r['key'], r['wohnungen_soll'], r['einwohner'], r['gemeinde'])):
    if soll <= 0 and ew <= 0: continue
    ids = idx.get(key, np.array([], int))
    gew = wbgf[ids]; a = 'zelle'
    sicher = (gew > 0) & (ist_wohn[ids] | (g['adressen'].to_numpy()[ids] > 0))   # Wohn-Tag oder Hausnummer
    if sicher.any() and soll > 0 and gew[sicher].sum() / soll >= W['min_wohn_bgf_je_wohnung_m2']:
        gew = np.where(sicher, gew, 0)   # Gebäude ohne Adresse und Wohn-Tag (Nebengebäude, Teile) bleiben leer
    if gew.sum() <= 0 and len(ids):   # Zelle ohne Wohngebäude: alle brauchbaren Gebäude der Zelle, auch solche, die OSM
        # nach dem Erdgeschoß als Geschäft, Büro oder öffentlich führt (Wohnungen darüber); Nebengebäude nicht
        gew = np.where(ist_neben[ids] | (g['flaeche_m2'].to_numpy()[ids] < W['min_grundriss_m2']), 0, g['bgf_m2'].to_numpy()[ids]); a = 'zelle_ersatz'
    if gew.sum() <= 0:   # nächstes Wohngebäude
        dist, k = baum.query([(key % 10_000_000) + 50, (key // 10_000_000) + 50])
        if dist > W['nachbar_max_m']: verloren += ew; continue   # keine Gebäudedaten in der Nähe
        ids = np.array([wohn_pos[k]]); gew = np.array([1.0]); a = 'nachbar'; ohne += 1
    n = int(round(soll)); e = efh[ids] & (gew > 0)
    dk = None
    if a == 'zelle' and geb_zelle[zi] > 0:
        dk = nach_klassen(soll, wbgf[ids], ist_wohn[ids] | (g['adressen'].to_numpy()[ids] > 0), klassen_zelle[zi], geb_zelle[zi])
    if dk is not None:
        d = dk; a = 'zensus_klassen'
    elif a == 'zelle' and e.any():   # erst je Einfamilienhaus eine Wohnung, der Rest nach Wohn-BGF auf die übrigen
        d = np.zeros(len(ids), int)
        if n >= e.sum():
            d[e] = 1; m = ~e & (gew > 0)
            d += ganzzahlig(n - e.sum(), np.where(m, gew, 0) if m.any() else np.where(e, gew, 0))
        else:
            d[e] = ganzzahlig(n, gew[e])
    else:
        d = ganzzahlig(soll, gew)
    if ew > 0 and d.sum() == 0: d = ganzzahlig(max(1, ew / 2), gew)
    wohnungen[ids] += d
    einwohner[ids] += ganzzahlig(ew, d.astype(float) if d.sum() else gew)
    art[ids[d > 0]] = a

out = pd.DataFrame({'id': g['id'], 'zelle_n': zn.astype('int32'), 'zelle_e': ze.astype('int32'), 'wohnanteil': anteil.round(2),
                    'wohn_bgf_m2': wbgf.round(0), 'wohnungen': wohnungen.astype('int32'), 'einwohner': einwohner.astype('int32'),
                    'zuordnung': art})
out.to_parquet(P.daten('gebaeude_wohnen.parquet'), compression='zstd', index=False)

# --- Prüfung ----------------------------------------------------------------------------------------------
pr = {'wohnungen': int(wohnungen.sum()), 'wohnungen_soll': round(float(r['wohnungen_soll'].sum())), 'einwohner': int(einwohner.sum()),
      'einwohner_raster': int(r['einwohner'].sum()), 'einwohner_ohne_gebaeude': int(verloren), 'gebaeude_mit_wohnungen': int((wohnungen > 0).sum()),
      'zellen_an_nachbarn': ohne, 'herkunft_zellen': r['herkunft'].value_counts().to_dict()}
klassen = lambda w: [int((w == 1).sum()), int((w == 2).sum()), int((w >= 3).sum())]
pr['gebaeude_1_2_3plus'] = klassen(wohnungen)
if 'geb_whg_insgesamt' in r:   # DE: Gebäude nach Wohnungszahl im Zensus (3+ = 3–6, 7–12, 13+)
    s = lambda c: int(r[c].fillna(0).sum()) if c in r else 0
    pr['zensus_gebaeude_1_2_3plus'] = [s('geb_whg_1_wohnung'), s('geb_whg_2_wohnungen'),
                                       s('geb_whg_3bis6_wohnungen') + s('geb_whg_7bis12_wohnungen') + s('geb_whg_13undmehr_wohnungen')]
# AT: Register-Gebäude der Kernstadt, wenn sie ein eigener Bezirk ist (Statutarstadt)
kern = P['kernstadt']
if kern in gem and gem[kern]['land'] == 'AT':
    gb = pd.read_parquet(STAEDTE / '_national' / 'AT' / 'gebaeude_bezirk.parquet')
    gb = gb[(gb['bezirk'] == gem[kern]['gkz'][:3]) & (gb['jahr'] == gb['jahr'].max())].set_index('typ')['n']
    if gem[kern]['gkz'][3:] == '01' and len(gb):
        mk = np.array([n == kern for n in r['gemeinde']])
        kz = set(r['key'][mk])
        im_kern = np.array([k in kz for k in zkey])
        pr['kernstadt'] = {'gebaeude_1_2_3plus': klassen(wohnungen[im_kern]), 'register_1_2_3plus': [int(gb.get(1, 0)), int(gb.get(2, 0)), int(gb.get(3, 0))],
                           'wohnungen': int(wohnungen[im_kern].sum())}
je_gem = r.groupby('gemeinde').agg(soll=('wohnungen_soll', 'sum'), ew=('einwohner', 'sum'))
pr['gemeinden'] = {n: {'wohnungen_soll': round(float(v.soll)), 'einwohner': int(v.ew)} for n, v in je_gem.iterrows()}
json.dump(pr, open(P.daten('wohnungen_pruefung.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
print(f"{pr['wohnungen']} Wohnungen (Soll {pr['wohnungen_soll']}) in {pr['gebaeude_mit_wohnungen']} Gebäuden, {pr['einwohner']} Einwohner "
      f"(Raster {pr['einwohner_raster']}) | Gebäude 1/2/3+ Wohnungen: {pr['gebaeude_1_2_3plus']}"
      + (f" | Zensus: {pr['zensus_gebaeude_1_2_3plus']}" if 'zensus_gebaeude_1_2_3plus' in pr else '')
      + (f" | Kernstadt {pr['kernstadt']}" if 'kernstadt' in pr else '') + f" | {ohne} Zellen an Nachbargebäude")
