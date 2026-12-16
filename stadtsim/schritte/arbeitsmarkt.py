"""Arbeitsmarkt je Gemeinde: Erwerbsbeteiligung, Arbeitsplätze, Pendler, Branchen (Grundlage für Betriebe und Jobvergabe).

Aufruf: python -m stadtsim.schritte.arbeitsmarkt <stadt>   ->  daten/arbeitsmarkt.json

AT  Gemeindetabelle (Statistik Austria, jüngstes Jahr): Beschäftigte am Arbeitsort, Arbeitsstätten, Unternehmen,
    Erwerbstätigenquote 15–64, Arbeitslosenquote, Auspendleranteil (Stufe A/B). Erwerbsquoten nach Alter × Geschlecht des
    Bundeslands aus der Erwerbsprognose; Branchenanteile Österreichs aus der VGR (Stufe B).
DE  Zensus 2022: Erwerbstätige, Erwerbslose, Erwerbstätige nach Alter × Geschlecht und Wirtschaftszweig am Wohnort, je
    Gemeinde ab 10 000 Einwohnern, sonst die Quoten des Kreises (Stufe A/B). Arbeitsplätze am Arbeitsort fehlen in offenen
    Daten: werden im Schritt betriebe aus der Nichtwohnfläche geschätzt und auf die Erwerbstätigen der Region skaliert (L).
"""
import csv, json
import pandas as pd
from stadtsim.profil import aus_argv, STAEDTE

P = aus_argv()
NAT = STAEDTE / '_national'
gem_stat = P.json('daten', 'gemeinden_statistik.json') if P.daten('gemeinden_statistik.json').exists() else {}
bev = P.json('daten', 'bevoelkerung_gemeinden.json')['gemeinden']
zahl = lambda x: float(str(x).replace(',', '.')) if str(x).strip() not in ('', 'None') else None

aus, quellen = {}, {}
if any(d['land'] == 'AT' for d in bev.values()):
    zeilen = list(csv.DictReader(open(NAT / 'AT' / 'statistik_austria_gemtab.csv', encoding='utf8'), delimiter=';'))
    jahr = max(z['JAHR'] for z in zeilen); gt = {z['GCD']: z for z in zeilen if z['JAHR'] == jahr}
    eq = pd.read_parquet(NAT / 'AT' / 'erwerbsquoten.parquet')
    br = pd.read_parquet(NAT / 'AT' / 'branchen.parquet')
    quellen['AT'] = {'gemeinden': f'Statistik Austria, Gemeindetabelle {jahr}', 'erwerbsquoten': 'Statistik Austria, Erwerbsprognose (Bundesland)',
                     'branchen': 'Statistik Austria, VGR ÖNACE A*10 (Österreich)'}
    for nm, d in bev.items():
        if d['land'] != 'AT': continue
        z = gt.get(d['gkz'])
        q = eq[eq['bundesland'] == int(d['gkz'][0])]
        aus[nm] = {'land': 'AT', 'gkz': d['gkz'],
                   'arbeitsplaetze': int(z['BESCH_AST']) if z else None, 'arbeitsstaetten': int(z['AST']) if z else None,
                   'unternehmen': int(z['UNT']) if z else None,
                   'erwerbstaetigenquote_15_64': zahl(z['EWTQ_15BIS64']) / 100 if z else None,
                   'arbeitslosenquote': zahl(z['ALQ_15PLUS']) / 100 if z else None,
                   'auspendler_anteil': zahl(z['AUSPENDLER']) / 100 if z else None,
                   'erwerbsquoten': {'alter_von': sorted(q['alter_von'].unique().tolist()),
                                     'm': q[q['geschlecht'] == 1].sort_values('alter_von')['quote'].round(4).tolist(),
                                     'w': q[q['geschlecht'] == 2].sort_values('alter_von')['quote'].round(4).tolist(), 'bezug': 'Erwerbspersonen'},
                   'branchen': dict(zip(br['branche'], br['anteil'].round(4))), 'branchen_bezug': 'Österreich, Arbeitsplätze',
                   'stufe': 'A/B'}
if any(d['land'] == 'DE' for d in bev.values()):
    e = pd.read_parquet(NAT / 'DE' / 'erwerb.parquet')
    import pyarrow.parquet as pq
    grenzen = [int(x) for x in pq.read_schema(NAT / 'DE' / 'erwerb.parquet').metadata[b'et_alter_untergrenze'].decode().split(',')]
    e = e.astype(object).where(e.notna(), None)   # fehlend = None
    gm = {r['ags']: r for r in e[e['ebene'] == 'gemeinde'].to_dict('records')}
    kr = {r['ars']: r for r in e[e['ebene'] == 'kreis'].to_dict('records')}
    quellen['DE'] = {'erwerb': 'Zensus 2022, Regionaltabelle Bildung und Erwerbstätigkeit (Gemeinde ab 10 000 Einwohnern, sonst Kreis)'}
    wz = {'A': ['wz_A'], 'B-E': ['wz_BC', 'wz_DE'], 'F': ['wz_F'], 'G-I': ['wz_G_I'], 'H+J': ['wz_H_J'], 'K': ['wz_K'], 'L-N': ['wz_L_N'],
          'O': ['wz_O'], 'P-U': ['wz_P_U']}
    for nm, d in bev.items():
        if d['land'] != 'DE': continue
        r = gm.get(d['gkz']); ebene = 'gemeinde'
        if r is None or not r.get('erwerbstaetige'): r = kr.get(d['gkz'][:5]); ebene = 'kreis'
        if r is None: continue
        ew15 = r['ew15'] or 1
        alter_m = [r.get(f'et_alter{i}_m') for i in range(1, 8)]; alter_w = [r.get(f'et_alter{i}_w') for i in range(1, 8)]
        aus[nm] = {'land': 'DE', 'gkz': d['gkz'], 'bezug': ebene, 'arbeitsplaetze': None,
                   'erwerbstaetige_anteil_15plus': r['erwerbstaetige'] / ew15, 'erwerbslose_anteil_15plus': (r['erwerbslose'] or 0) / ew15,
                   'erwerbstaetige_nach_alter': {'alter_von': grenzen, 'm': alter_m, 'w': alter_w, 'summe': r['erwerbstaetige'],
                                                 'hinweis': 'Anteile; bei Bezug Kreis auf die Gemeinde zu skalieren'},
                   'branchen_wohnort': {k: sum((r.get(c) or 0) for c in v) / max(r['erwerbstaetige'], 1) for k, v in wz.items()},
                   'schueler_anteil': (r.get('schueler') or 0) / max(ew15, 1) if r.get('schueler') else None,
                   'stufe': 'A' if ebene == 'gemeinde' else 'B'}
json.dump({'quellen': quellen, 'gemeinden': aus, 'ohne_angaben': [n for n in bev if n not in aus]},
          open(P.daten('arbeitsmarkt.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
ap = sum(x['arbeitsplaetze'] or 0 for x in aus.values())
print(f"{len(aus)} Gemeinden | Arbeitsplätze (AT, amtlich) {ap}" + (f" | ohne Angaben: {', '.join(n for n in bev if n not in aus)}" if len(aus) < len(bev) else ''))
