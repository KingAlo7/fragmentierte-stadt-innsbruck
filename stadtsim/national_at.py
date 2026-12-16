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


if __name__ == '__main__':
    roh = Path(sys.argv[1]); roh.mkdir(parents=True, exist_ok=True)
    was = sys.argv[2:] or ['raster', 'alter', 'haushalte', 'wohnungen']
    for w in was: globals()[w](roh)
