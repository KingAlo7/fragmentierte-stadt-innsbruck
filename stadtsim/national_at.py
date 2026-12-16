"""Nationale Grunddaten Österreich aufbereiten (einmalig, Ergebnis liegt im Repo unter staedte/_national/AT/).

    python -m stadtsim.national_at <rohordner> [raster] [alter] [haushalte]

Lädt fehlende Rohdateien nach <rohordner> und schreibt kompakte Parquet-Dateien. Alle Quellen: Statistik Austria, CC BY 4.0.

raster     Wohnbevölkerung im 100-m-Raster ETRS89-LAEA (INSPIRE), Stand 1.1. -> bevoelkerung_100m.parquet (n, e, einwohner;
           n/e = Ecke unten links in EPSG:3035)
alter      Bevölkerung am Jahresanfang nach Gemeinde, Geschlecht und Einzelaltersjahr (OGD BevStand) -> alter_geschlecht.parquet
           (gkz, geschlecht 1=m 2=w, alter 0..100 [100 = 100+], n)
wohnungen  Gebäude- und Wohnungszählung (Registerzählung), Bezirke: Wohnungen mit/ohne Hauptwohnsitz -> wohnungen_bezirk.parquet
           (bezirk, jahr, gesamt, mit_hws); Gebäude nach Typ -> gebaeude_bezirk.parquet (bezirk, jahr, typ, n;
           typ 1 = eine Wohnung, 2 = zwei, 3 = drei und mehr, 4 = Gemeinschaften, 5 = Nicht-Wohngebäude)
erwerb     Erwerbsquoten (Erwerbspersonen ohne geringfügig Beschäftigte / Bevölkerung) nach Bundesland, Alter (5 J.)
           und Geschlecht aus der Erwerbsprognose (Trendszenario, laufendes Jahr) -> erwerbsquoten.parquet
           (bundesland, alter_von, geschlecht, quote); Geschlecht über das Verhältnis der Quoten in Österreich
branchen   Beschäftigungsverhältnisse nach ÖNACE A*10, Mittel der letzten vier Quartale (VGR) -> branchen.parquet
           (branche, jobs, anteil)
haushalte  Privathaushalte nach Größe je Bundesland, Haushaltsprognose (OGD HH_Proj) -> haushalte_bundesland.parquet
           (bundesland, jahr, groesse 1..6 [6 = 6+], n)
"""
import csv, re, sys, urllib.request, zipfile
from pathlib import Path
import pyarrow as pa, pyarrow.parquet as pq
from stadtsim.profil import STAEDTE

ZIEL = STAEDTE / '_national' / 'AT'
OGD = 'https://data.statistik.gv.at/data/'
RASTER_URL = 'https://www.statistik.at/gs-inspire/www/inspire2/download/daten/pd_popreg_100m_7767c33f-302c-11e3-beb4-0000c1ab0db6.zip'
BEVSTAND = 'OGD_bevstandjbab2002_BevStand_2026'
HHPROJ = 'OGD_f1741_HH_Proj_202301'
GWZ_WHG = 'OGD_rzgwz_gwz_zr_whg_GWZ_WHG_1'
ERW_BL = 'OGD_f1333_PR_ERW_3'     # Erwerbsprognose: Bundesland × Alter (5 J.) × Erwerbsperson
ERW_AT = 'OGD_f1333_PR_ERW_2'     # Erwerbsprognose: Österreich × Alter (5 J.) × Geschlecht × Erwerbsperson
VGR_ERW = 'OGD_vgr109_VGR_Erwerb_1'   # VGR: Beschäftigungsverhältnisse nach ÖNACE A*10, Quartale
# Branchen (ÖNACE 2008, A*10 ohne die Teilsumme C) -> Kurzcode
BRANCHEN = {'WISEK-1': 'A', 'WISEK-2': 'B-E', 'WISEK-4': 'F', 'WISEK-5': 'G-I', 'WISEK-6': 'J', 'WISEK-7': 'K', 'WISEK-8': 'L',
            'WISEK-9': 'M-N', 'WISEK-10': 'O-Q', 'WISEK-11': 'R-U'}
GWZ_GEB = 'OGD_rzgwz_gwz_zr_geb_GWZ_GEB_1'


def holen(roh, url):
    p = roh / url.rsplit('/', 1)[1]
    if not p.exists():
        print('lade', url, flush=True)
        urllib.request.urlretrieve(url, p)
    return p


def schreiben(spalten, name, meta):
    t = pa.table(spalten).replace_schema_metadata({k: str(v) for k, v in meta.items()})
    pq.write_table(t, ZIEL / name, compression='zstd')
    print(name, t.num_rows, 'Zeilen')


def raster(roh):
    z = holen(roh, RASTER_URL)
    zelle = re.compile(rb'CRS3035RES100mN(\d+)E(\d+)')
    wert = re.compile(rb'<pd:value>(\d+)</pd:value>')
    stand = None
    n, e, w = [], [], []
    with zipfile.ZipFile(z) as zf:
        gml = next(i for i in zf.namelist() if i.endswith('.gml'))
        v = None
        with zf.open(gml) as f:
            for zeile in f:
                if stand is None and b'periodOfReference' in zeile: stand = b''
                if stand == b'' and (m := re.search(rb'(\d{4}-\d\d-\d\d)', zeile)): stand = m.group(1)
                if (m := wert.search(zeile)): v = int(m.group(1)); continue
                if v is not None and (m := zelle.search(zeile)):
                    n.append(int(m.group(1))); e.append(int(m.group(2))); w.append(v); v = None
    schreiben({'n': pa.array(n, pa.int32()), 'e': pa.array(e, pa.int32()), 'einwohner': pa.array(w, pa.int32())}, 'bevoelkerung_100m.parquet',
              {'quelle': 'Statistik Austria, Wohnbevölkerung nach 100m ETRS-LAEA Raster (INSPIRE), CC BY 4.0', 'url': RASTER_URL,
               'stand': (stand or b'').decode(), 'crs': 'EPSG:3035', 'zelle': 'Ecke unten links, 100 m'})
    print(sum(w), 'Einwohner')


def alter(roh):
    p = holen(roh, OGD + BEVSTAND + '.csv')
    gkz, ges, alt, anz = [], [], [], []
    jahr = None
    with open(p, encoding='utf8') as f:
        for z in csv.DictReader(f, delimiter=';'):
            jahr = z['C-A10-0'].split('-')[1]
            gkz.append(z['C-GRGEMAKT-0'].split('-')[1]); ges.append(int(z['C-C11-0'].split('-')[1]))
            a = z['C-GALTEJ112-0']   # GALTEJ112-1 = 0 Jahre … GALTEJ112-100 = 99 Jahre, GALT5J100-21 = 100 und älter
            alt.append(100 if a == 'GALT5J100-21' else int(a.removeprefix('GALTEJ112-')) - 1)
            anz.append(int(z['F-ISIS-1']))
    schreiben({'gkz': gkz, 'geschlecht': pa.array(ges, pa.int8()), 'alter': pa.array(alt, pa.int8()), 'n': pa.array(anz, pa.int32())},
              'alter_geschlecht.parquet', {'quelle': 'Statistik Austria, Bevölkerung zu Jahresbeginn nach Gemeinde, Alter, Geschlecht (OGD), CC BY 4.0',
                                           'url': OGD + BEVSTAND + '.csv', 'stand': f'{jahr}-01-01', 'alter': '0..100, 100 = 100 und älter'})


def haushalte(roh):
    p = holen(roh, OGD + HHPROJ + '.csv')
    bl, jahr, gr, anz = [], [], [], []
    with open(p, encoding='utf8') as f:
        for z in csv.DictReader(f, delimiter=';'):
            b = z['C-B00-0'].split('-')[1]
            if b == '0': continue
            bl.append(int(b)); jahr.append(int(z['C-A10-0'].split('-')[1])); gr.append(int(z['C-B52_6-0'].split('-')[1]))
            anz.append(int(z['F-ISIS-725']))   # Jahresdurchschnitt
    schreiben({'bundesland': pa.array(bl, pa.int8()), 'jahr': pa.array(jahr, pa.int16()), 'groesse': pa.array(gr, pa.int8()), 'n': pa.array(anz, pa.int32())},
              'haushalte_bundesland.parquet', {'quelle': 'Statistik Austria, Haushaltsprognose: Privathaushalte nach Größe und Bundesland, Jahresdurchschnitt (OGD), CC BY 4.0',
                                               'url': OGD + HHPROJ + '.csv', 'groesse': '1..6, 6 = 6 und mehr Personen',
                                               'bundesland': '1 B, 2 K, 3 NÖ, 4 OÖ, 5 S, 6 St, 7 T, 8 V, 9 W (= erste Ziffer der GKZ)'})


def wohnungen(roh):
    w = {}
    with open(holen(roh, OGD + GWZ_WHG + '.csv'), encoding='utf8') as f:
        for z in csv.DictReader(f, delimiter=';'):
            r = z['C-RZGEONAT2-0']
            if not r.startswith('FA20GEONAT2-'): continue
            k = (r.split('-')[1], int(z['C-ZRJAHR1-0']))
            w.setdefault(k, {})[z['C-GWZWSA2-0']] = int(z['F-GWZ_ZR_WHG'])
    k = sorted(w)
    schreiben({'bezirk': [x[0] for x in k], 'jahr': pa.array([x[1] for x in k], pa.int16()),
               'gesamt': pa.array([w[x].get('Total') for x in k], pa.int32()), 'mit_hws': pa.array([w[x].get('WSA2-1') for x in k], pa.int32())},
              'wohnungen_bezirk.parquet', {'quelle': 'Statistik Austria, Gebäude- und Wohnungszählung, Wohnungen nach Hauptwohnsitzangabe, Bezirke (OGD), CC BY 4.0',
                                           'url': OGD + GWZ_WHG + '.csv', 'bezirk': 'politischer Bezirk = erste drei Ziffern der GKZ (Wien: 901..923)'})
    bz, jahr, typ, anz = [], [], [], []
    with open(holen(roh, OGD + GWZ_GEB + '.csv'), encoding='utf8') as f:
        for z in csv.DictReader(f, delimiter=';'):
            r, t = z['C-RZGEONAT2-0'], z['C-GWZOBJTYP2-0']
            if not r.startswith('FA20GEONAT2-') or t == 'Total': continue
            bz.append(r.split('-')[1]); jahr.append(int(z['C-ZRJAHR1-0'])); typ.append(int(t.split('-')[1])); anz.append(int(z['F-GWZ_ZR_GEB']))
    schreiben({'bezirk': bz, 'jahr': pa.array(jahr, pa.int16()), 'typ': pa.array(typ, pa.int8()), 'n': pa.array(anz, pa.int32())},
              'gebaeude_bezirk.parquet', {'quelle': 'Statistik Austria, Gebäude- und Wohnungszählung, Gebäude nach Objekttyp, Bezirke (OGD), CC BY 4.0',
                                          'url': OGD + GWZ_GEB + '.csv', 'typ': '1 eine Wohnung, 2 zwei Wohnungen, 3 drei und mehr, 4 Gemeinschaften, 5 Nicht-Wohngebäude'})


def _csv(roh, name):
    with open(holen(roh, OGD + name + '.csv'), encoding='utf8') as f:
        return list(csv.DictReader(f, delimiter=';'))


def erwerb(roh):
    import datetime
    jahr = f'A10-{datetime.date.today().year}'
    bl, at = {}, {}
    for z in _csv(roh, ERW_BL):
        if z['C-PW84-0'] != 'PW84-1' or z['C-A10-0'] != jahr: continue
        k = (int(z['C-B00-0'].split('-')[1]), int(z['C-B35N-0'].split('-')[1]))
        bl.setdefault(k, [0, 0])[0 if z['C-A46-0'] == 'A46-1' else 1] += int(z['F-ISIS-1'])
    for z in _csv(roh, ERW_AT):
        if z['C-PW84-0'] != 'PW84-1' or z['C-A10-0'] != jahr: continue
        k = (int(z['C-B35N-0'].split('-')[1]), int(z['C-C11-0'].split('-')[1]))
        at.setdefault(k, [0, 0])[0 if z['C-A46-0'] == 'A46-1' else 1] += int(z['F-ISIS-1'])
    q = lambda v: v[0] / max(v[0] + v[1], 1)
    zeilen = []
    for (b, a), v in sorted(bl.items()):
        if b == 0: continue
        gesamt = q([at.get((a, 1), [0, 0])[0] + at.get((a, 2), [0, 0])[0], at.get((a, 1), [0, 0])[1] + at.get((a, 2), [0, 0])[1]])
        for sx in (1, 2):
            zeilen.append((b, 10 + 5 * a, sx, min(1.0, q(v) * q(at.get((a, sx), [0, 0])) / max(gesamt, 1e-9))))
    schreiben({'bundesland': pa.array([z[0] for z in zeilen], pa.int8()), 'alter_von': pa.array([z[1] for z in zeilen], pa.int8()),
               'geschlecht': pa.array([z[2] for z in zeilen], pa.int8()), 'quote': pa.array([round(z[3], 4) for z in zeilen], pa.float32())},
              'erwerbsquoten.parquet', {'quelle': 'Statistik Austria, Erwerbsprognose (Trendszenario), OGD, CC BY 4.0',
                                        'url': OGD + ERW_BL + '.csv; ' + OGD + ERW_AT + '.csv', 'jahr': jahr[4:],
                                        'alter_von': '15, 20, …, 75 (75 = 75 und älter)',
                                        'hinweis': 'Erwerbspersonen ohne geringfügig Erwerbstätige; Geschlecht über die Quoten Österreichs'})


def branchen(roh):
    z = [r for r in _csv(roh, VGR_ERW) if r['C-BEREIN-0'] == 'BEREIN-1' and len(r['C-A10-0']) == 9]   # Quartale, unbereinigt
    quartale = sorted({r['C-A10-0'] for r in z})[-4:]
    jobs = {}
    for r in z:
        if r['C-A10-0'] in quartale and r['C-WISEK12-0'] in BRANCHEN:
            jobs[BRANCHEN[r['C-WISEK12-0']]] = jobs.get(BRANCHEN[r['C-WISEK12-0']], 0) + float(r['F-JOBSI'].replace(',', '.')) * 1000 / 4
    summe = sum(jobs.values())
    k = list(BRANCHEN.values())
    schreiben({'branche': k, 'jobs': pa.array([round(jobs[x]) for x in k], pa.int32()), 'anteil': pa.array([jobs[x] / summe for x in k], pa.float32())},
              'branchen.parquet', {'quelle': 'Statistik Austria, VGR Erwerbstätigkeit nach ÖNACE A*10 (OGD), CC BY 4.0', 'url': OGD + VGR_ERW + '.csv',
                                   'quartale': ','.join(q[4:] for q in quartale), 'einheit': 'Beschäftigungsverhältnisse (Arbeitsplätze)'})


if __name__ == '__main__':
    roh = Path(sys.argv[1]); roh.mkdir(parents=True, exist_ok=True)
    was = sys.argv[2:] or ['raster', 'alter', 'haushalte', 'wohnungen', 'erwerb', 'branchen']
    for w in was: globals()[w](roh)
