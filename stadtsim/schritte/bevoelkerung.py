"""Bevölkerung und Haushalte: 100-m-Raster und Gemeinde-Randverteilungen (Grundlage der synthetischen Bevölkerung).

Aufruf: python -m stadtsim.schritte.bevoelkerung <stadt>
    -> daten/bevoelkerung_raster.parquet    Zellen im Untersuchungsgebiet (bbox; EPSG:3035, Ecke unten links), Gemeinde,
                                            Einwohner und je nach Land weitere Zellmerkmale
    Gemeinden, die über das Gebiet hinausreichen: einwohner_raster = ganze Gemeinde, einwohner_im_gebiet = Anteil im Gebiet;
    die Synthese skaliert die Gemeindeziele mit diesem Anteil.
    -> daten/bevoelkerung_gemeinden.json    je Gemeinde: Einwohner, Alter × Geschlecht, Haushalte nach Größe, Quellen

AT  Raster: Statistik Austria, Wohnbevölkerung 100 m (1.1.2026). Alter × Geschlecht: Bevölkerung nach Einzelaltersjahr
    (1.1.2026, Stufe A). Haushalte: Zahl = Einwohner × (Privathaushalte/Einwohner der Gemeinde laut Gemeindetabelle);
    Größenverteilung = Bundesland-Verteilung der Haushaltsprognose, so verschoben, dass sie die mittlere Haushaltsgröße
    der Gemeinde trifft (exponentielle Neigung, minimale Abweichung im Sinn der Kullback-Leibler-Divergenz). Stufe B.
DE  Zensus 2022 (15.5.2022): Raster mit Einwohnern, Alter (5er-Gruppen), Haushaltsgrößen, Gebäuden nach Wohnungszahl,
    Wohnungen nach Gebäudetyp, Wohnfläche und Nettokaltmiete; Gemeinden mit Geschlecht, Altersgruppen und
    Haushaltsgrößen (Stufe A, Werte mit Cell-Key-Methode leicht überlagert).
Andere Länder: keine Angaben; die Synthese fällt dann auf die Gebäudefläche zurück (Stufe L/S).
"""
import json, math
import numpy as np, pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
NAT = STAEDTE / '_national'
gem_stat = P.json('daten', 'gemeinden_statistik.json') if P.daten('gemeinden_statistik.json').exists() else {}
gem = []
for f in P.json('daten', 'boundaries.geojson')['features']:
    p = f['properties']
    if p['kind'] != 'gemeinde': continue
    gkz = p.get('gkz') or gem_stat.get(p['name'], {}).get('gkz') or ''
    land = 'AT' if len(gkz) == 5 else 'DE' if len(gkz) == 8 else ''
    gem.append({'name': p['name'], 'gkz': gkz, 'land': land, 'geom': shape(f['geometry'])})

zu_laea = Transformer.from_crs(4326, 3035, always_xy=True)
zu_ll = Transformer.from_crs(3035, 4326, always_xy=True)
for g in gem:
    g['laea'] = shapely.transform(g['geom'], lambda c: np.column_stack(zu_laea.transform(c[:, 0], c[:, 1])))


def zellen(datei, land):
    """Zellen einer nationalen Rasterdatei, deren Mittelpunkt in einer Gemeinde des Landes liegt -> (Tabelle, Gemeindenamen)."""
    gl = [g for g in gem if g['land'] == land]
    if not gl: return None, None
    w, s, e, n = shapely.union_all([g['laea'] for g in gl]).bounds
    t = pq.read_table(datei, filters=[('n', '>=', int(s) - 100), ('n', '<=', int(n)), ('e', '>=', int(w) - 100), ('e', '<=', int(e))])
    mx = t.column('e').to_numpy() + 50.0; my = t.column('n').to_numpy() + 50.0
    pkt = shapely.points(mx, my)
    name = np.full(len(pkt), None, dtype=object)
    for g in gl:
        shapely.prepare(g['laea'])
        name[shapely.contains(g['laea'], pkt) & (name == None)] = g['name']   # noqa: E711
    m = name != None   # noqa: E711
    return t.filter(pa.array(m)), name[m]


teile = []
quellen = {}
# --- Österreich ---------------------------------------------------------------------------------------------
if any(g['land'] == 'AT' for g in gem):
    rd = NAT / 'AT' / 'bevoelkerung_100m.parquet'
    t, namen = zellen(rd, 'AT')
    meta = pq.read_schema(rd).metadata
    quellen['raster_AT'] = {'quelle': meta[b'quelle'].decode(), 'stand': meta[b'stand'].decode(), 'stufe': 'A'}
    teile.append(pa.table({'n': t['n'], 'e': t['e'], 'gemeinde': pa.array(namen.tolist()), 'land': pa.array(['AT'] * len(namen)),
                           'einwohner': t['einwohner']}))
# --- Deutschland --------------------------------------------------------------------------------------------
if any(g['land'] == 'DE' for g in gem):
    t, namen = zellen(NAT / 'DE' / 'gitter_einwohner.parquet', 'DE')
    meta = pq.read_schema(NAT / 'DE' / 'gitter_einwohner.parquet').metadata
    quellen['raster_DE'] = {'quelle': meta[b'quelle'].decode(), 'stand': meta[b'stand'].decode(), 'stufe': 'A'}
    basis = pa.table({'n': t['n'], 'e': t['e'], 'gemeinde': pa.array(namen.tolist()), 'land': pa.array(['DE'] * len(namen)),
                      'einwohner': t['einwohner']})
    import pandas as pd
    df = basis.to_pandas()
    for merkmal, praefix in [('alter', 'alter_'), ('haushalte', 'hh_'), ('gebaeude_wohnungen', 'geb_whg_'),
                             ('wohnungen_typ', 'whg_typ_'), ('wohnflaeche', 'wfl_'), ('miete', '')]:
        z, _ = zellen(NAT / 'DE' / f'gitter_{merkmal}.parquet', 'DE')
        z = z.to_pandas()
        z.columns = ['n', 'e'] + [praefix + c.lower() for c in z.columns[2:]]
        df = df.merge(z, on=['n', 'e'], how='outer')
    # Zellen nur in Merkmalsdateien (ohne Einwohner, z. B. Gebäude ohne Bewohner): Gemeinde nachtragen
    fehlt = df['gemeinde'].isna()
    if fehlt.any():
        pkt = shapely.points(df.loc[fehlt, 'e'] + 50.0, df.loc[fehlt, 'n'] + 50.0)
        nm = np.full(len(pkt), None, dtype=object)
        for g in gem:
            if g['land'] == 'DE': nm[shapely.contains(g['laea'], pkt) & (nm == None)] = g['name']   # noqa: E711
        df.loc[fehlt, 'gemeinde'] = nm; df.loc[fehlt, 'land'] = 'DE'; df.loc[fehlt, 'einwohner'] = 0
    df['einwohner'] = df['einwohner'].fillna(0).astype('int32')
    teile.append(pa.Table.from_pandas(df, preserve_index=False))

if teile:
    import pandas as pd
    df = pd.concat([t.to_pandas() for t in teile], ignore_index=True)
    df['einwohner'] = df['einwohner'].astype('int32')
    raster = pa.Table.from_pandas(df, preserve_index=False)
else:
    raster = pa.table({'n': pa.array([], pa.int32()), 'e': pa.array([], pa.int32()), 'gemeinde': pa.array([], pa.string()),
                       'land': pa.array([], pa.string()), 'einwohner': pa.array([], pa.int32())})
lon, lat = zu_ll.transform(raster['e'].to_numpy().astype(float) + 50, raster['n'].to_numpy().astype(float) + 50)
raster = raster.append_column('lon', pa.array(np.round(lon, 6))).append_column('lat', pa.array(np.round(lat, 6)))
raster = raster.sort_by([('gemeinde', 'ascending'), ('n', 'ascending'), ('e', 'ascending')])
# ganze Gemeinden zählen, aber nur Zellen im Untersuchungsgebiet behalten (dort gibt es Gebäudedaten)
ew_gesamt = {}
for nm, ew in zip(raster['gemeinde'].to_pylist(), raster['einwohner'].to_pylist()): ew_gesamt[nm] = ew_gesamt.get(nm, 0) + (ew or 0)
bs, bw, bn, be = P.bbox
m = (pc.greater_equal(raster['lat'], bs).to_numpy(zero_copy_only=False) & pc.less_equal(raster['lat'], bn).to_numpy(zero_copy_only=False)
     & pc.greater_equal(raster['lon'], bw).to_numpy(zero_copy_only=False) & pc.less_equal(raster['lon'], be).to_numpy(zero_copy_only=False))
raster = raster.filter(pa.array(m))
raster = raster.replace_schema_metadata({'crs': 'EPSG:3035', 'zelle': 'n/e = Ecke unten links, 100 m; lon/lat = Mittelpunkt',
                                         'quellen': json.dumps(quellen, ensure_ascii=False)})
pq.write_table(raster, P.daten('bevoelkerung_raster.parquet'), compression='zstd')
ew_raster = {}
for nm, ew in zip(raster['gemeinde'].to_pylist(), raster['einwohner'].to_pylist()): ew_raster[nm] = ew_raster.get(nm, 0) + (ew or 0)


# --- Randverteilungen je Gemeinde ---------------------------------------------------------------------------
def neigen(q, mittel, werte):
    """Verteilung q über die Größen werte so neigen (p ∝ q·exp(θ·k)), dass der Mittelwert = mittel ist."""
    q = np.asarray(q, float); q = q / q.sum(); k = np.asarray(werte, float)
    lo, hi = -5.0, 5.0
    for _ in range(80):
        th = (lo + hi) / 2; p = q * np.exp(th * k); p /= p.sum()
        if (p * k).sum() < mittel: lo = th
        else: hi = th
    return p


aus = {}
if any(g['land'] == 'AT' for g in gem):
    import csv
    ag = pq.read_table(NAT / 'AT' / 'alter_geschlecht.parquet').to_pandas()
    ag_meta = pq.read_schema(NAT / 'AT' / 'alter_geschlecht.parquet').metadata
    hh = pq.read_table(NAT / 'AT' / 'haushalte_bundesland.parquet').to_pandas()
    hh_meta = pq.read_schema(NAT / 'AT' / 'haushalte_bundesland.parquet').metadata
    gemtab = list(csv.DictReader(open(NAT / 'AT' / 'statistik_austria_gemtab.csv', encoding='utf8'), delimiter=';'))
    gt_jahr = max(z['JAHR'] for z in gemtab)
    gt = {z['GCD']: z for z in gemtab if z['JAHR'] == gt_jahr}
    stand = ag_meta[b'stand'].decode(); jahr = int(stand[:4])
    MITTEL_6 = 6.6   # mittlere Größe der Klasse "6 und mehr" (Annahme; österreichweit rund 6,5–6,8)
    for g in [g for g in gem if g['land'] == 'AT']:
        a = ag[ag.gkz == g['gkz']]
        if a.empty: continue
        m = np.zeros(101, int); w = np.zeros(101, int)
        for ges, alt, n in zip(a.geschlecht, a.alter, a.n): (m if ges == 1 else w)[alt] += n
        ew = int(m.sum() + w.sum())
        d = {'land': 'AT', 'gkz': g['gkz'], 'stand': stand, 'einwohner': ew, 'einwohner_raster': ew_gesamt.get(g['name'], 0),
             'einwohner_im_gebiet': ew_raster.get(g['name'], 0),
             'alter': {'gruppen': list(range(101)), 'm': m.tolist(), 'w': w.tolist(), 'stufe': 'A',
                       'quelle': ag_meta[b'quelle'].decode()}}
        z = gt.get(g['gkz'])
        if z:
            phh, bev = int(z['PHH']), int(z['BEV_ABSOLUT'])
            hgr = float(z['HH_SIZE'].replace(',', '.'))
            bl = hh[(hh.bundesland == int(g['gkz'][0])) & (hh.jahr == jahr)].sort_values('groesse')
            p = neigen(bl.n.to_numpy(), hgr, [1, 2, 3, 4, 5, MITTEL_6])
            anzahl = round(ew * phh / bev)
            d['haushalte'] = {'anzahl': anzahl, 'groessen': [round(x * anzahl) for x in p], 'groesse_mittel': hgr,
                              'personen_in_privathaushalten': round(anzahl * hgr), 'stufe': 'B',
                              'quelle': f'Statistik Austria: Gemeindetabelle {gt_jahr} (Privathaushalte, mittlere Größe); '
                                        + hh_meta[b'quelle'].decode() + f' {jahr}, Bundesland {g["gkz"][0]}',
                              'methode': 'Anzahl = Einwohner × Privathaushalte/Einwohner; Größen = Bundesland-Verteilung, '
                                         'exponentiell auf die mittlere Haushaltsgröße der Gemeinde geneigt'}
        aus[g['name']] = d

if any(g['land'] == 'DE' for g in gem):
    gm = pq.read_table(NAT / 'DE' / 'gemeinden.parquet')
    gm_meta = gm.schema.metadata
    gruppen = [int(x) for x in gm_meta[b'alter_gruppen_untergrenze'].decode().split(',')]
    gm = {r['ags']: r for r in gm.to_pylist()}
    # 5-Jahres-Altersgruppen je Gemeinde aus dem 100-m-Gitter (ganze Gemeinde, auch außerhalb des Gebiets; gesperrte Zellen fehlen)
    a5_spalten = ['unter5'] + [f'a{i}bis{i + 4}' for i in range(5, 90, 5)] + ['a90undaelter']
    a5 = {}
    t5, n5 = zellen(NAT / 'DE' / 'gitter_alter.parquet', 'DE')
    if t5 is not None:
        import pandas as pd
        d5 = t5.select(a5_spalten).to_pandas().fillna(0); d5['gemeinde'] = n5
        a5 = {k: v.tolist() for k, v in d5.groupby('gemeinde')[a5_spalten].sum().iterrows()}
    for g in [g for g in gem if g['land'] == 'DE']:
        r = gm.get(g['gkz'])
        if not r: continue
        alter = [r.get(f'alter_{i:02d}') for i in range(1, len(gruppen) + 1)]
        hgr = [r.get(f'hh_groesse_{i}') for i in range(1, 7)]
        d = {'land': 'DE', 'gkz': g['gkz'], 'stand': gm_meta[b'stand'].decode(), 'einwohner': r['einwohner'],
             'einwohner_raster': ew_gesamt.get(g['name'], 0), 'einwohner_im_gebiet': ew_raster.get(g['name'], 0),
             'alter': {'gruppen': gruppen, 'gesamt': alter, 'maennlich': r.get('maennlich'), 'weiblich': r.get('weiblich'),
                       'stufe': 'A', 'quelle': gm_meta[b'quelle'].decode(),
                       'hinweis': 'Alter und Geschlecht nur getrennt; Cell-Key-Methode, gesperrte Werte = null; '
                                  'gitter_5j = Summe der 5-Jahres-Gruppen des 100-m-Gitters (Form innerhalb der Gruppen)',
                       'gitter_5j': [int(x) for x in a5[g['name']]] if g['name'] in a5 else None}}
        if r.get('hh_insgesamt'):
            d['haushalte'] = {'anzahl': r['hh_insgesamt'], 'groessen': hgr, 'typen': [r.get(f'hh_typ_{i}') for i in range(1, 6)],
                              'typen_namen': ['Einpersonenhaushalt', 'Paar ohne Kind', 'Paar mit Kind(ern)', 'Alleinerziehend',
                                              'Mehrpersonenhaushalt ohne Kernfamilie'],
                              'stufe': 'A', 'quelle': gm_meta[b'quelle'].decode()}
        aus[g['name']] = d

ohne = [g['name'] for g in gem if g['name'] not in aus]
json.dump({'quellen': quellen, 'gemeinden': aus, 'ohne_angaben': ohne},
          open(P.daten('bevoelkerung_gemeinden.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=0)
ew_g = sum(d['einwohner'] for d in aus.values()); ew_r = sum(d['einwohner_raster'] for d in aus.values())
print(f'{raster.num_rows} Zellen im Gebiet, {sum(ew_raster.values())} Einwohner (ganze Gemeinden {sum(ew_gesamt.values())}) | {len(aus)} Gemeinden mit Angaben '
      f'({ew_g} Einwohner, Raster {ew_r}, {100 * (ew_r - ew_g) / max(ew_g, 1):+.2f} %)' + (f' | ohne: {", ".join(ohne)}' if ohne else ''))
for nm, d in sorted(aus.items(), key=lambda x: -x[1]['einwohner'])[:3]:
    print(f"  {nm}: {d['einwohner']} EW, Raster {d['einwohner_raster']} ({100 * (d['einwohner_raster'] - d['einwohner']) / d['einwohner']:+.2f} %)"
          + (f", {d['haushalte']['anzahl']} Haushalte" if 'haushalte' in d else ''))
