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
Wirtschaft (Phase E):
io         Input-Output-Tabelle 2021 (Güter × Güter, Mio. EUR, aus der PDF-Publikation) -> io_tabelle.parquet (zeile, Güter-
           und Endnachfragespalten); Zeilen: Gütercodes und Wertschöpfungskomponenten, Beschäftigungsverhältnisse
vgr        Produktion und Bruttowertschöpfung nach ÖNACE-Abteilungen, jüngstes Jahr und 2021 -> vgr_branchen.parquet
konsum     Konsumausgaben der privaten Haushalte nach 48 Verwendungszwecken, jüngstes Jahr -> konsum_coicop.parquet
loehne     Bruttobezüge ganzjährig Beschäftigter je ÖNACE-Abschnitt (Lohnsteuerstatistik) -> loehne.parquet
gemeinden  Gemeindefinanzen je Gemeinde (Einnahmen, Ausgaben, Abgaben, Ertragsanteile, Schulden) -> gemeinden_finanzen.parquet
gueterverkehr  Straßengüterverkehr österreichischer Lkw, Tonnen nach Verkehrsart, letzte vier Quartale -> gueterverkehr.parquet
Wohnungsmarkt (Phase F):
immopreise Immobilien-Durchschnittspreise (Transaktionen der letzten fünf Jahre, Preisniveau des jüngsten Jahres, geometrische
           Mittel, EUR/m²): Eigentumswohnungen je Bezirk × Bauperiode × Wohnfläche, ohne und mit Außenfläche ->
           immo_wohnungen.parquet; Häuser je Bezirk × Grundstückskategorie × Bauperiode × Wohnfläche -> immo_haeuser.parquet;
           Baugrundstücke je Gemeinde -> immo_baugrund.parquet (gkz, eur_m2; bezirk mit Bezirksdurchschnitt)
wohnkosten Mikrozensus Wohnen (Tabellenband): Mieten der Hauptmietwohnungen je Bundesland nach Merkmalen (Rechtsverhältnis,
           Bauperiode, Gemeindegröße, Haushalt, Mietvertragsdauer) -> mieten.parquet; Rechtsverhältnis und Bauperiode der
           Hauptwohnsitzwohnungen nach Merkmalen (Österreich) -> rechtsverhaeltnis.parquet, bauperiode.parquet (Anteile in %);
           Rechtsverhältnis getrennt nach Gebäuden mit 1–2 und 3+ Wohnungen -> rechtsverhaeltnis_1_2_whg.parquet, _3_whg.parquet;
           Mietvertragsdauer der Hauptmietwohnungen nach Merkmalen (Anteile in %, Mittel und Median in Jahren) -> mietdauer.parquet
Prüfung Wirtschaft (Stichproben):
lse        Leistungs- und Strukturstatistik 2024 (rechtliche Einheiten, ÖNACE B–N und S95): je Abschnitt und Abteilung
           Unternehmen, Beschäftigte, Personalaufwand, Umsatz, Produktionswert, Käufe, Bruttowertschöpfung -> lse_abteilungen.parquet;
           Arbeitsstätten je Abschnitt und NUTS-3-Region (Beschäftigte, Umsatz, Bruttolöhne, Bruttowertschöpfung) -> lse_nuts3.parquet;
           Nächtigungen des letzten vollen Jahres nach gewerblichen und privaten Unterkünften (Tourismusstatistik) -> naechtigungen.parquet
binnenwanderung  Wanderungen innerhalb Österreichs je Gemeindepaar und Jahr (Summe über Staatsangehörigkeit und Geschlecht),
           letzte fünf Jahre, nur Paare mit Gemeinden der Bundesländer in BINNEN_BL -> binnenwanderung.parquet
           (jahr, von, nach, n); von = nach: Umzüge innerhalb der Gemeinde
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
VGR_PROD = 'OGD_vgr106_VGR_HA_Prod_2'  # VGR: Produktion nach ÖNACE-Abteilungen, jährlich (Mio. EUR)
VGR_BWS = 'OGD_vgr105_VGR_HA_Bws_2'    # VGR: Bruttowertschöpfung nach ÖNACE-Abteilungen, jährlich
VGR_KONSUM = 'OGD_vgr104_VGR_Konsum_2' # VGR: Konsumausgaben der privaten Haushalte nach Verwendungszweck (48 Gruppen)
LST = 'OGD__steuer_lst_ab_2021_2_LST_2_2'   # Lohnsteuerstatistik nach ÖNACE-Abschnitten
GEM_HH = 'OGD_gem_basis_quer1_GemHH_BQ_1'   # Gemeindefinanzen: ausgewählte Haushaltsdaten je Gemeinde
GVK = 'OGD_gvk_ware_2010_GVK_W10_1'      # Straßengüterverkehr österreichischer Lkw: Tonnen nach Verkehrsart, Quartale
IO_PDF = 'https://www.statistik.at/fileadmin/publications/Input_Output_Tabellen_2021_Web.pdf'
# Branchen (ÖNACE 2008, A*10 ohne die Teilsumme C) -> Kurzcode
BRANCHEN = {'WISEK-1': 'A', 'WISEK-2': 'B-E', 'WISEK-4': 'F', 'WISEK-5': 'G-I', 'WISEK-6': 'J', 'WISEK-7': 'K', 'WISEK-8': 'L',
            'WISEK-9': 'M-N', 'WISEK-10': 'O-Q', 'WISEK-11': 'R-U'}
GWZ_GEB = 'OGD_rzgwz_gwz_zr_geb_GWZ_GEB_1'
IMMO = 'https://www.statistik.at/fileadmin/pages/222/'
IMMO_JAHR = 2025
WOHNEN_MZ = 'https://www.statistik.at/fileadmin/pages/351/Tabellenband_2025.ods'
BINNEN = 'OGDEXT_BINNENWAND_1'
LSE = 'https://www.statistik.at/fileadmin/pages/172/'
LSE_RE, LSE_ARB = 'G_RE1_Rechtliche_Einheiten_Hauptergebnisse_2024.ods', 'G_ARB_Arbeitsstaetten_Hauptergebnisse_nach_NUTS3_Regionen.ods'
TOURISMUS = 'OGD_touextsai_Tour_UA_1'
PRIVATQUARTIERE = {'BBTR-60', 'BBTR-61', 'BBTR-86', 'BBTR-87', 'BBTR-999'}
BINNEN_BL = ('5', '7')   # Salzburg, Tirol (Bundesland = erste Ziffer der Gemeindekennziffer)
BUNDESLAENDER = ['Burgenland', 'Kärnten', 'Niederösterreich', 'Oberösterreich', 'Salzburg', 'Steiermark', 'Tirol', 'Vorarlberg', 'Wien']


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
    q21 = [q for q in sorted({r['C-A10-0'] for r in z}) if q[4:8] == '2021']   # A10-2021Q1 …: Jahr der Input-Output-Tabelle
    j21 = {}
    for r in z:
        if r['C-A10-0'] in q21 and r['C-WISEK12-0'] in BRANCHEN:
            j21[BRANCHEN[r['C-WISEK12-0']]] = j21.get(BRANCHEN[r['C-WISEK12-0']], 0) + float(r['F-JOBSI'].replace(',', '.')) * 1000 / max(len(q21), 1)
    k = list(BRANCHEN.values())
    schreiben({'branche': k, 'jobs': pa.array([round(jobs[x]) for x in k], pa.int32()), 'anteil': pa.array([jobs[x] / summe for x in k], pa.float32()),
               'jobs_2021': pa.array([round(j21.get(x, 0)) for x in k], pa.int32())},
              'branchen.parquet', {'quelle': 'Statistik Austria, VGR Erwerbstätigkeit nach ÖNACE A*10 (OGD), CC BY 4.0', 'url': OGD + VGR_ERW + '.csv',
                                   'quartale': ','.join(q[4:] for q in quartale), 'einheit': 'Beschäftigungsverhältnisse (Arbeitsplätze)'})


def a10(abteilung):
    """ÖNACE-Abteilung (zwei Ziffern, auch Bereiche wie 05-07) -> Branche A*10."""
    a = int(str(abteilung)[:2])
    for grenze, b in ((3, 'A'), (39, 'B-E'), (43, 'F'), (56, 'G-I'), (63, 'J'), (66, 'K'), (68, 'L'), (82, 'M-N'), (88, 'O-Q')):
        if a <= grenze: return b
    return 'R-U'


def _codes(roh, name, spalte):
    with open(holen(roh, OGD + name + '_' + spalte + '.csv'), encoding='utf8') as f:
        return {r['code']: r['name'] for r in csv.DictReader(f, delimiter=';')}


def io(roh):
    """Input-Output-Tabelle 2021 (Güter × Güter, Herstellungspreise, inländische Produktion und Importe, Mio. EUR) aus der
    PDF-Publikation (die Excel-Fassung ist kostenpflichtig). Spalten werden gegen die Zeile Summe geprüft."""
    from stadtsim import io_pdf
    p = holen(roh, IO_PDF)
    df, gueter, abw = io_pdf.lesen(p)
    pruef = {k: float(v) for k, v in abw.items() if k != 'Lagerveränderungen'}   # Lagerveränderungen: negative Werte, nicht gebraucht
    if max(pruef.values()) > 10: raise SystemExit(f'Input-Output-Tabelle: Spaltensummen weichen ab {sorted(pruef.items(), key=lambda x: -x[1])[:5]}')
    df = df.reset_index().rename(columns={'index': 'zeile'})
    schreiben({c: (pa.array(df[c].tolist()) if c == 'zeile' else pa.array(df[c].astype(float).tolist(), pa.float64())) for c in df.columns},
              'io_tabelle.parquet', {'quelle': 'Statistik Austria, Input-Output-Tabelle 2021, Tabelle 4 (Herstellungspreise, inländische Produktion '
                                     'und Importe, Güter × Güter, Mio. EUR), aus der PDF-Publikation gelesen', 'url': IO_PDF, 'jahr': '2021',
                                     'gueter': ','.join(gueter), 'pruefung': f'größte Abweichung der Spaltensummen {max(pruef.values()):.0f} Mio. EUR (Rundung)'})


def vgr(roh):
    """Produktion und Bruttowertschöpfung nach ÖNACE-Abteilungen, jüngstes Jahr und 2021 (Jahr der Input-Output-Tabelle)."""
    namen = _codes(roh, VGR_PROD, 'C-OENACE_ABT-0')
    werte = {}
    for name, feld in ((VGR_PROD, 'produktion'), (VGR_BWS, 'bws')):
        for r in _csv(roh, name):
            werte.setdefault((r['C-A10-0'][4:], r['C-OENACE_ABT-0']), {})[feld] = float(r['F-ISIS-4575'].replace(',', '.'))
    jahre = sorted({j for j, _ in werte})
    jahr = max(j for j in jahre if all('produktion' in v and 'bws' in v for (jj, _), v in werte.items() if jj == j))
    zeilen = []
    for j in sorted({jahr, '2021'}):
        for (jj, abt), v in werte.items():
            if jj != j or abt not in namen: continue
            code = namen[abt].strip().split(' ')[0]
            if not code[:2].isdigit(): continue   # Summen und Abschnitte
            zeilen.append((int(j), code, namen[abt].strip(), a10(code), v.get('produktion', float('nan')), v.get('bws', float('nan'))))
    zeilen.sort()
    schreiben({'jahr': pa.array([z[0] for z in zeilen], pa.int16()), 'abteilung': [z[1] for z in zeilen], 'name': [z[2] for z in zeilen],
               'branche': [z[3] for z in zeilen], 'produktion_mio': [z[4] for z in zeilen], 'bws_mio': [z[5] for z in zeilen]},
              'vgr_branchen.parquet', {'quelle': 'Statistik Austria, VGR Hauptaggregate: Produktion und Bruttowertschöpfung nach ÖNACE-Abteilungen, '
                                       'nominell (OGD), CC BY 4.0', 'url': OGD + VGR_PROD + '.csv; ' + OGD + VGR_BWS + '.csv', 'jahr': jahr})


def konsum(roh):
    """Konsumausgaben der privaten Haushalte nach 48 Verwendungszwecken (COICOP), jüngstes Jahr, Mio. EUR."""
    namen = _codes(roh, VGR_KONSUM, 'C-VGRHAG3_10-0')
    rs = _csv(roh, VGR_KONSUM)
    jahr = max(r['C-A10-0'] for r in rs)
    z = [(int(r['C-VGRHAG3_10-0']), namen[r['C-VGRHAG3_10-0']].strip(), float(r['F-NOMI'].replace(',', '.'))) for r in rs if r['C-A10-0'] == jahr]
    z.sort()
    schreiben({'gruppe': pa.array([x[0] for x in z], pa.int16()), 'name': [x[1] for x in z], 'mio': [x[2] for x in z]},
              'konsum_coicop.parquet', {'quelle': 'Statistik Austria, VGR: Konsumausgaben der privaten Haushalte nach Verwendungszwecken, nominell (OGD), '
                                        'CC BY 4.0', 'url': OGD + VGR_KONSUM + '.csv', 'jahr': jahr[4:],
                                        'hinweis': 'Gruppe 47 = Ausgaben Gebietsfremder im Inland, 48 = Ausgaben Inländer im Ausland'})


def loehne(roh):
    """Bruttobezüge ganzjährig unselbständig Beschäftigter je ÖNACE-Abschnitt (Lohnsteuerstatistik), jüngstes Jahr."""
    namen = _codes(roh, LST, 'C-LOENACE_08_1-0')
    rs = _csv(roh, LST)
    jahr = max(r['C-A10-0'] for r in rs)
    summe = {}
    for r in rs:
        if r['C-A10-0'] != jahr or r['C-BEZD_2-0'] != '1': continue
        m = re.search(r'<([A-U])>', namen.get(r['C-LOENACE_08_1-0'], ''))
        if not m: continue
        s_ = summe.setdefault(m.group(1), [0.0, 0])
        s_[0] += float(r['F-KZ210']); s_[1] += int(r['F-Z_INSGES'])
    abschnitt = {'A': 'A', 'U': 'R-U', 'L': 'L', 'F': 'F', 'J': 'J', 'K': 'K'}
    for b in 'BCDE': abschnitt[b] = 'B-E'
    for b in 'GHI': abschnitt[b] = 'G-I'
    for b in 'MN': abschnitt[b] = 'M-N'
    for b in 'OPQ': abschnitt[b] = 'O-Q'
    for b in 'RST': abschnitt[b] = 'R-U'
    k = sorted(summe)
    schreiben({'abschnitt': k, 'branche': [abschnitt[x] for x in k], 'bruttobezuege_eur': [summe[x][0] for x in k],
               'faelle': pa.array([summe[x][1] for x in k], pa.int32()), 'je_fall_eur': [summe[x][0] / max(summe[x][1], 1) for x in k]},
              'loehne.parquet', {'quelle': 'Statistik Austria, Lohnsteuerstatistik nach ÖNACE-Abschnitten, ganzjährig Beschäftigte (OGD), CC BY 4.0',
                                 'url': OGD + LST + '.csv', 'jahr': jahr[4:], 'einheit': 'Bruttobezüge in EUR je Jahr (inkl. 13./14. Gehalt)'})


def gemeinden(roh):
    """Gemeindefinanzen je Gemeinde (ausgewählte Haushaltsdaten), jüngstes verfügbares Jahr (Rechnungsabschluss, VRV 1997)."""
    rs = _csv(roh, GEM_HH)
    jahr = max(r['C-A10-0'] for r in rs)
    f = lambda r, k: float(r[k].replace(',', '.') or 0)
    z = [r for r in rs if r['C-A10-0'] == jahr]
    schreiben({'gkz': [r['C-C41-2'] for r in z], 'einwohner': pa.array([int(f(r, 'F-EINWOHNER')) for r in z], pa.int32()),
               'ausgaben_ordentlich': [f(r, 'F-SUMME_1') for r in z], 'einnahmen_ordentlich': [f(r, 'F-SUMME_2') for r in z],
               'ausgaben_ausserordentlich': [f(r, 'F-SUMME_5') for r in z], 'einnahmen_ausserordentlich': [f(r, 'F-SUMME_6') for r in z],
               'gemeindeabgaben': [f(r, 'F-SEIN_SUMME') for r in z], 'gebuehren': [f(r, 'F-SEIN_GEBUEHREN') for r in z],
               'ertragsanteile': [f(r, 'F-SEIN_ERTRAG') for r in z], 'schulden': [f(r, 'F-SCHU_SUMME') for r in z]},
              'gemeinden_finanzen.parquet', {'quelle': 'Statistik Austria, Gemeindefinanzen: ausgewählte Haushaltsdaten (OGD), CC BY 4.0',
                                             'url': OGD + GEM_HH + '.csv', 'jahr': jahr[4:], 'einheit': 'EUR',
                                             'hinweis': 'jüngstes Jahr im Datensatz; ab 2020 Rechnungsabschlüsse nach VRV 2015, hier nicht enthalten'})


def gueterverkehr(roh):
    """Transportaufkommen des Straßengüterverkehrs (Tonnen, österreichische Lkw) je Verkehrsart, Summe der letzten vier Quartale."""
    namen = _codes(roh, GVK, 'C-GVK89-0')
    rs = _csv(roh, GVK)
    q = sorted({r['C-GVKQUARTAL-0'] for r in rs})[-4:]
    t = {}
    for r in rs:
        if r['C-GVKQUARTAL-0'] in q:
            k = namen[r['C-GVK89-0']].strip(); t[k] = t.get(k, 0) + float(r['F-GVKTONNEN'])
    k = sorted(t)
    schreiben({'verkehrsart': k, 'tonnen': [t[x] for x in k]}, 'gueterverkehr.parquet',
              {'quelle': 'Statistik Austria, Straßengüterverkehr: Transportaufkommen nach Verkehrsart (österreichische Lkw), OGD, CC BY 4.0',
               'url': OGD + GVK + '.csv', 'quartale': ','.join(q), 'einheit': 'Tonnen je Jahr (Summe der vier Quartale)'})


def _bezirksname(x):
    """'Innsbruck-Stadt 2)' -> 'innsbruck-stadt'; 'Salzburg(Stadt)' -> 'salzburg(stadt)' (Fußnoten und Leerzeichen weg)."""
    n = re.sub(r'\s+', ' ', re.sub(r'\s*\d+\)', '', str(x))).strip().lower()
    n = re.sub(r'\s*\(stadt\)$', '-stadt', n); n = re.sub(r'^stadt (.+)$', r'\1-stadt', n); n = re.sub(r' stadt$', '-stadt', n)
    return n


def _bezirk_suchen(name, bezirke):
    """Bezirkskennziffer zum Namen: genau, Wiener Gemeindebezirk (Wien 7.,Neubau -> 907) oder eindeutiges erstes Wort."""
    n = _bezirksname(name)
    if n in bezirke: return bezirke[n]
    m = re.match(r'wien (\d+)\.', n)
    if m: return f'9{int(m.group(1)):02d}'
    kand = {v for k, v in bezirke.items() if k.split()[0] == n.split()[0]}
    return kand.pop() if len(kand) == 1 else ''


def _klasse(t):
    """'Weniger als 60 m²' -> (0, 60); '60 - 84 m²' -> (60, 84); 'Mehr als 84 m²' -> (84, None)."""
    z = [int(x) for x in re.findall(r'\d+', str(t).replace('m²', ''))]
    if str(t).startswith('Weniger'): return 0, z[0]
    if str(t).startswith('Mehr'): return z[0], None
    return z[0], z[1]


PERIODEN = [(None, 1960), (1961, 1990), (1991, None)]


def _preisblaetter(pfad, bezirke, art):
    """Preistabellen (Wohnungen oder Häuser): Blöcke mit Titelzeile, Kopf (Bauperiode, Wohnfläche) und Zeilen je Bezirk."""
    from stadtsim import ods
    aus = {k: [] for k in ('bundesland', 'bezirk', 'name', 'variante', 'baujahr_von', 'baujahr_bis', 'flaeche_von', 'flaeche_bis', 'eur_m2')}
    for bl, zeilen in ods.lesen(pfad).items():
        if bl not in BUNDESLAENDER: continue
        variante, klassen = None, None
        for z in zeilen:
            erster = z[0] if z else None
            if isinstance(erster, str) and erster.startswith('Durchschnittspreise'):
                variante = ('mit_aussen' if 'mit Außen' in erster else 'ohne_aussen') if art == 'wohnungen' else \
                    re.search(r'Kategorie (\w)', erster).group(1)
            elif erster is None and len(z) >= 10 and isinstance(z[1], str) and 'm²' in z[1]:
                klassen = [_klasse(x) for x in z[1:10]]
            elif isinstance(erster, str) and klassen and len(z) >= 10 and all(isinstance(x, float) for x in z[1:10]):
                bz = _bezirk_suchen(erster, bezirke)
                for i, v in enumerate(z[1:10]):
                    (pv, pb), (fv, fb) = PERIODEN[i // 3], klassen[i]
                    for k, w in zip(aus, (bl, bz, erster, variante, pv, pb, fv, fb, v)): aus[k].append(w)
    return aus


def immopreise(roh):
    from stadtsim import ods
    q = lambda n: IMMO + f'{n}{IMMO_JAHR}.ods'
    meta = {'quelle': f'Statistik Austria, Immobilien-Durchschnittspreise {IMMO_JAHR} (Kaufpreissammlung/Grundbuch), CC BY 4.0',
            'hinweis': 'geometrische Mittel der Transaktionen der letzten fünf Jahre, auf das Preisniveau des Jahres angepasst'}
    # Baugrund je Gemeinde; liefert zugleich Bezirksnamen -> Bezirkskennziffer
    gkz, gem, bez, eur, bezirke = [], [], [], [], {}
    for bl, zeilen in ods.lesen(holen(roh, q('Baugrundstueckspreise'))).items():
        if bl not in BUNDESLAENDER: continue
        b = None
        for z in zeilen:
            if len(z) < 5 or not isinstance(z[4], float): continue
            if z[0] and z[1]: b = str(z[0]).strip(); bezirke[_bezirksname(z[1])] = b
            gkz.append(str(z[2]).strip() if z[2] else ''); gem.append(str(z[3])); bez.append(b); eur.append(z[4])
    schreiben({'gkz': gkz, 'gemeinde': gem, 'bezirk': bez, 'eur_m2': eur}, 'immo_baugrund.parquet',
              {**meta, 'url': q('Baugrundstueckspreise'), 'einheit': 'EUR je m² Baugrundstück', 'gkz': "leer = Bezirksdurchschnitt"})
    for art, datei, name in (('wohnungen', 'Wohnungspreise', 'immo_wohnungen.parquet'), ('haeuser', 'Haeuserpreise', 'immo_haeuser.parquet')):
        aus = _preisblaetter(holen(roh, q(datei)), bezirke, art)
        fehlt = sorted({n for n, b in zip(aus['name'], aus['bezirk']) if not b})
        if fehlt: print('  ohne Bezirkskennziffer:', fehlt)
        schreiben(aus, name, {**meta, 'url': q(datei), 'einheit': 'EUR je m² Wohnfläche',
                              'variante': 'Wohnungen: ohne_aussen / mit_aussen (Balkon, Terrasse, Garten); Häuser: Grundstückskategorie A/B/C',
                              'klassen': 'baujahr_von/bis und flaeche_von/bis: leer = offen'})


def _merkmalsblatt(zeilen, spalten):
    """Tabellen des Tabellenbands: Gruppenzeilen (nur Text) und Wertzeilen (Merkmal, Zahlen) -> Liste (Gruppe, Merkmal, Werte)."""
    from stadtsim import ods
    gruppe, aus = '', []
    for z in zeilen:
        if not z or not isinstance(z[0], str) or z[0].startswith(('Q:', 'Tabelle', 'Merkmal')): continue
        if len(z) == 1: gruppe = re.sub(r'(?<=[a-zäöüß])\d+$', '', z[0].strip()); continue
        werte = [ods.zahl(x) for x in z[1:1 + spalten]]
        if sum(w is not None for w in werte) == 0 and all(x in (None, '-', '–') for x in z[1:]): continue
        # Fußnotenziffern hängen am Wort (Mietvertragsdauer1); Jahreszahlen (vor 1919) bleiben
        aus.append((gruppe or 'Insgesamt', re.sub(r'(?<=[a-zäöüß])\d+$', '', z[0].strip()).strip(), werte + [None] * (spalten - len(werte))))
    return aus


def wohnkosten(roh):
    from stadtsim import ods
    b = ods.lesen(holen(roh, WOHNEN_MZ))
    meta = {'quelle': 'Statistik Austria, Mikrozensus Wohnen 2025, Tabellenband, CC BY 4.0', 'url': WOHNEN_MZ}
    # Mieten je Bundesland: Tab1_14 (Burgenland) .. Tab1_22 (Wien); Spalten wie im Kopf der Tabelle
    namen = ['wohnungen_1000', 'miete_bk', 'miete_bk_m2', 'miete', 'miete_m2', 'bk', 'bk_m2', 'bk_anteil', 'garage']
    aus = {k: [] for k in ['bundesland', 'gruppe', 'merkmal'] + namen}
    for i, bl in enumerate(BUNDESLAENDER):
        for g, m, w in _merkmalsblatt(b[f'Tab1_{14 + i}'], len(namen)):
            aus['bundesland'].append(bl); aus['gruppe'].append(g); aus['merkmal'].append(m)
            for k, v in zip(namen, w): aus[k].append(v)
    schreiben(aus, 'mieten.parquet', {**meta, 'tabellen': 'Tab1_14 bis Tab1_22', 'einheit': 'EUR je Monat (pro Wohnung bzw. pro m²)',
                                      'hinweis': 'Hauptmietwohnungen mit Nettomiete > 0; miete = ohne Betriebskosten, bk = Betriebskosten'})
    rv = ['insgesamt_1000', 'hauseigentum', 'wohnungseigentum', 'gemeinde', 'genossenschaft', 'andere_hauptmiete', 'sonstige']
    for tab, name, sp in (('Tab1_3', 'rechtsverhaeltnis.parquet', rv),
                          ('Tab1_3a', 'rechtsverhaeltnis_1_2_whg.parquet', ['insgesamt_1000', 'eigentum', 'hauptmiete', 'sonstige']),
                          ('Tab1_3b', 'rechtsverhaeltnis_3_whg.parquet', ['insgesamt_1000', 'eigentum', 'gemeinde', 'genossenschaft',
                                                                          'andere_hauptmiete', 'sonstige']),
                          ('Tab1_12', 'mietdauer.parquet', ['wohnungen_1000', 'bis_2', 'a2_5', 'a5_10', 'a10_20', 'a20_30', 'ab_30', 'mittel_jahre',
                                                             'median_jahre']),
                          ('Tab1_1', 'bauperiode.parquet', ['insgesamt_1000', 'vor_1919', 'a1919_1944', 'a1945_1960', 'a1961_1970', 'a1971_1980',
                                                            'a1981_1990', 'a1991_2000', 'a2001_2010', 'a2011_spaeter'])):
        aus = {k: [] for k in ['gruppe', 'merkmal'] + sp}
        for g, m, w in _merkmalsblatt(b[tab], len(sp)):
            aus['gruppe'].append(g); aus['merkmal'].append(m)
            for k, v in zip(sp, w): aus[k].append(v)
        schreiben(aus, name, {**meta, 'tabelle': tab, 'einheit': 'Anteile in % der Hauptwohnsitzunterkünfte, insgesamt in 1 000'})


def binnenwanderung(roh):
    """Streamt die große CSV-Datei (alle Gemeindepaare seit 2002) und behält die letzten fünf Jahre für BINNEN_BL."""
    pfad = holen(roh, f'https://data.statistik.gv.at/data/{BINNEN}.csv')
    summe = {}
    # ohne Kopfzeile; Spalten laut _HEADER.csv: Jahr, Herkunftsgemeinde, Zielgemeinde, Staatsangehörigkeit, Geschlecht, Anzahl
    ij, iv, iz, ia = 0, 1, 2, 5
    with open(pfad, encoding='utf-8-sig') as f:
        for zeile in f:
            t = zeile.rstrip('\n').split(';')
            v, z = t[iv].split('-', 1)[1], t[iz].split('-', 1)[1]   # GRGEMAKT-70101
            if v[:1] not in BINNEN_BL and z[:1] not in BINNEN_BL: continue
            k = (int(t[ij][4:]), v, z); summe[k] = summe.get(k, 0) + int(t[ia])
    jahre = sorted({k[0] for k in summe})[-5:]
    k = sorted(x for x in summe if x[0] in jahre)
    schreiben({'jahr': pa.array([x[0] for x in k], pa.int16()), 'von': [x[1] for x in k], 'nach': [x[2] for x in k],
               'n': pa.array([summe[x] for x in k], pa.int32())}, 'binnenwanderung.parquet',
              {'quelle': 'Statistik Austria, Wanderungen innerhalb Österreichs (OGD, einheitlicher Gebietsstand), CC BY 4.0',
               'url': f'https://data.statistik.gv.at/data/{BINNEN}.csv', 'bundeslaender': ','.join(BINNEN_BL),
               'hinweis': 'Personen (Hauptwohnsitzwechsel); von = nach: Umzug innerhalb der Gemeinde'})


def lse(roh):
    from stadtsim import ods
    z = next(iter(ods.lesen(holen(roh, LSE + LSE_RE)).values()))
    k = ['code', 'name', 'stufe', 'unternehmen', 'beschaeftigte', 'unselbstaendig', 'personalaufwand', 'erloese', 'umsatz', 'produktionswert',
         'kaeufe', 'wiederverkauf', 'bws', 'betriebsueberschuss']
    aus = {x: [] for x in k}
    for r in z:
        if len(r) < 14 or not isinstance(r[2], float) or r[2] > 2: continue
        code = str(r[0] or '').strip()
        code = code[1:] if r[2] == 2 else code        # Abteilung I55 -> 55, Abschnitt bleibt Buchstabe
        if not code: continue
        aus['code'].append(code); aus['name'].append(str(r[1])); aus['stufe'].append(int(r[2]))
        for i, x in enumerate(k[3:], 3):
            v = ods.zahl(r[i]); aus[x].append(None if v is None else v * (1000 if i >= 6 else 1))
    schreiben(aus, 'lse_abteilungen.parquet', {'quelle': 'Statistik Austria, Leistungs- und Strukturstatistik 2024, rechtliche Einheiten, CC BY 4.0',
                                                'url': LSE + LSE_RE, 'einheit': 'EUR (Beträge), Personen im Jahresdurchschnitt',
                                                'stufe': '1 = Abschnitt (Buchstabe), 2 = Abteilung (zweistellig)'})
    z = next(iter(ods.lesen(holen(roh, LSE + LSE_ARB)).values()))
    k = ['abschnitt', 'nuts', 'region', 'arbeitsstaetten', 'beschaeftigte', 'unselbstaendig', 'umsatz', 'bruttoloehne', 'investitionen', 'vorleistungen', 'bws']
    aus = {x: [] for x in k}
    for r in z:
        if len(r) < 12 or not isinstance(r[2], str) or not r[2].startswith('AT') or not isinstance(r[4], float): continue
        aus['abschnitt'].append(str(r[0] or 'INSGESAMT').strip()); aus['nuts'].append(r[2]); aus['region'].append(str(r[3]))
        for i, x in enumerate(k[3:], 4):
            v = ods.zahl(r[i]); aus[x].append(None if v is None else v * (1000 if i >= 7 else 1))
    schreiben(aus, 'lse_nuts3.parquet', {'quelle': 'Statistik Austria, Leistungs- und Strukturstatistik 2024, Arbeitsstätten nach NUTS 3, CC BY 4.0',
                                          'url': LSE + LSE_ARB, 'einheit': 'EUR (Beträge), Personen im Jahresdurchschnitt'})
    summe = {}
    with open(holen(roh, OGD + TOURISMUS + '.csv'), encoding='utf8') as f:
        for r in csv.DictReader(f, delimiter=';'):
            m = r['C-SDB_TIT-0']
            if len(m) != 6: continue
            art = 'privat' if r['C-BBTR-0'] in PRIVATQUARTIERE else 'gewerblich'
            summe.setdefault(int(m[:4]), {}).setdefault(art, [0, set()])
            summe[int(m[:4])][art][0] += int(r['F-UEB'] or 0); summe[int(m[:4])][art][1].add(m)
    jahr = max(j for j, v in summe.items() if len(v['gewerblich'][1]) == 12)
    schreiben({'jahr': [jahr, jahr], 'art': ['gewerblich', 'privat'], 'naechtigungen': [summe[jahr]['gewerblich'][0], summe[jahr]['privat'][0]]},
              'naechtigungen.parquet', {'quelle': 'Statistik Austria, Tourismusstatistik: Nächtigungen nach Unterkunftsarten (OGD), CC BY 4.0',
                                        'url': OGD + TOURISMUS + '.csv', 'hinweis': 'privat = Privatquartiere und private Ferienwohnungen'})


if __name__ == '__main__':
    roh = Path(sys.argv[1]); roh.mkdir(parents=True, exist_ok=True)
    was = sys.argv[2:] or ['raster', 'alter', 'haushalte', 'wohnungen', 'erwerb', 'branchen', 'io', 'vgr', 'konsum', 'loehne', 'gemeinden', 'gueterverkehr']
    for w in was: globals()[w](roh)
