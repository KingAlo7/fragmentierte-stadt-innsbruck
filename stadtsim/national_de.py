"""Nationale Grunddaten Deutschland aufbereiten: Zensus 2022 (Stichtag 15.05.2022), Statistisches Bundesamt, dl-de/by-2-0.

    python -m stadtsim.national_de <rohordner> [gitter] [gemeinden]

Ergebnis unter staedte/_national/DE/ (nicht im Repo, zu groß; mit diesem Befehl neu erzeugbar):

gitter     100-m-Gitter ETRS89-LAEA, je Merkmal eine Datei gitter_<merkmal>.parquet mit n, e (Ecke unten links, EPSG:3035)
           und den Spalten des Zensus. Gesperrte Felder ("–") sind leer (null). Nur einzelne Merkmale: gitter:baujahr,eigentum
           Wohnungsmarkt: baujahr (Wohnungen nach Baujahresklassen), eigentum (Eigentümerquote in %), leerstand und
           leerstand_markt (Leerstandsquote, marktaktive Leerstandsquote in %), miete (Nettokaltmiete je m²)
erwerb     Erwerbsstatus, Erwerbstätige nach Alter und Wirtschaftszweig (Gemeinden ab 10 000 Einwohnern, Kreise) -> erwerb.parquet
gemeinden  Regionaltabellen auf Gemeindeebene -> gemeinden.parquet (ags 8-stellig, name, einwohner, Geschlecht,
           Altersgruppen, Haushaltsgrößen, Haushaltstypen)

Die Werte sind mit der Cell-Key-Methode leicht überlagert: Teilsummen ergeben nicht genau die Summen. Die Einwohnerzahl
(insgesamt) ist davon ausgenommen.
"""
import io, sys, urllib.request, zipfile
from pathlib import Path
import pyarrow as pa, pyarrow.csv as pcsv, pyarrow.compute as pc, pyarrow.parquet as pq
from stadtsim.profil import STAEDTE

ZIEL = STAEDTE / '_national' / 'DE'
BASIS = 'https://www.destatis.de/static/DE/zensus/gitterdaten/'
QUELLE = 'Statistisches Bundesamt (Destatis), Zensus 2022, dl-de/by-2-0'
STAND = '2022-05-15'
# Merkmal -> (Zip-Datei, Spalten-Umbenennung; nicht genannte Spalten außer Kennung/Mittelpunkt bleiben, wie sie heißen)
GITTER = {
    'einwohner': ('Zensus2022_Bevoelkerungszahl.zip', {'Einwohner': 'einwohner'}),
    'alter': ('Alter_5er-Jahresgruppen_100mGitter.zip', {'Insgesamt_Bevoelkerung': 'insgesamt'}),
    'haushalte': ('Zensus2022_Groesse_des_privaten_Haushalts_in_Gitterzellen.zip', {'Insgesamt_Haushalte': 'insgesamt'}),
    'gebaeude_wohnungen': ('Gebaeude_nach_Anzahl_der_Wohnungen_im_Gebaeude.zip', {'Insgesamt_Gebaeude': 'insgesamt'}),
    'wohnungen_typ': ('Wohnungen_nach_Gebaeudetyp_Groesse.zip', {'Insgesamt_Wohnungen': 'insgesamt'}),
    'miete': ('Durchschnittliche_Nettokaltmiete_und_Anzahl_der_Wohnungen.zip', {'durchschnMieteQM': 'miete_m2', 'AnzahlWohnungen': 'wohnungen'}),
    'wohnflaeche': ('Flaeche_der_Wohnung_10m2_Intervalle.zip', {'Insgesamt_Wohnungen': 'insgesamt'}),
    # Wohnungsmarkt (Phase F)
    'baujahr': ('Wohnungen_mod_MZ_Baujahresklassen_in_Gitterzellen.zip', {'Insgesamt_Wohnungen': 'insgesamt'}),
    'eigentum': ('Eigentuemerquote_in_Gitterzellen.zip', {'Eigentuemerquote': 'quote'}),
    'leerstand': ('Leerstandsquote_in_Gitterzellen.zip', {'Leerstandsquote': 'quote'}),
    'leerstand_markt': ('Marktaktive_Leerstandsquote_in_Gitterzellen.zip', {'marktaktive_Leerstandsquote': 'quote'}),
    # Prüfung der synthetischen Bevölkerung (nicht im Modell verwendet)
    'hh_typ': ('Typ_des_privaten_Haushalts_Familien.zip', {'Insgesamt_Haushalte': 'insgesamt'}),
    'hh_groesse_mittel': ('Durchschnittliche_Haushaltsgroesse_in_Gitterzellen.zip', {'DurchschnHHGroesse': 'mittel'}),
    'anteil_u18': ('Anteil_unter_18-jaehrige_in_Gitterzellen.zip', {'AnteilUnter18': 'anteil'}),
}
KOMMA = {'durchschnMieteQM', 'Eigentuemerquote', 'Leerstandsquote', 'marktaktive_Leerstandsquote', 'DurchschnHHGroesse', 'AnteilUnter18'}   # Dezimalwerte
TABELLEN = {   # Datei, Blatt, Spalten-Umbenennung (Präfix-Ersetzung)
    'bevoelkerung': ('Regionaltabelle_Bevoelkerung.xlsx', 'CSV-Einwohnerzahl', {'EWZ': 'einwohner'}),
    'demografie': ('Regionaltabelle_Demografie.xlsx', 'CSV-Demografie',
                   {'0_Insgesamt_': 'einwohner_demografie', 'GESCHLECHT__1': 'maennlich', 'GESCHLECHT__2': 'weiblich', 'Alter_infr__': 'alter_'}),
    'haushalte': ('Regionaltabelle_Haushalte.xlsx', 'CSV-Haushalte', {'0_Insgesamt_': 'hh_insgesamt', 'HH_SIZE_NAT__': 'hh_groesse_', 'HHTYP_FAM__': 'hh_typ_'}),
}
# Erwerbstätigkeit (Zensus-Haushaltsstichprobe: nur Gemeinden ab 10 000 Einwohnern und alle Kreise; gerundet auf 10)
ERWERB = ('Regionaltabelle_Bildung_Erwerbstaetigkeit.xlsx', {
    'CSV-Erwerbsstatus': {'ERWERBSTAT_KURZ_STP': 'ew15', 'ERWERBSTAT_KURZ_STP__1': 'erwerbspersonen', 'ERWERBSTAT_KURZ_STP__11': 'erwerbstaetige',
                          'ERWERBSTAT_KURZ_STP__11_M': 'erwerbstaetige_m', 'ERWERBSTAT_KURZ_STP__11_W': 'erwerbstaetige_w',
                          'ERWERBSTAT_KURZ_STP__12': 'erwerbslose', 'ERWERBSTAT_KURZ_STP__2': 'nichterwerbspersonen'},
    'CSV-ET_Alter': {f'ET_ALTER_ERW__{i}_{g}': f'et_alter{i}_{g.lower()}' for i in range(1, 8) for g in 'MW'},
    'CSV-ET_Wirtschaftszweig': {'ET_WIRTSZWG_STP__1': 'wz_A', 'ET_WIRTSZWG_STP__21': 'wz_BC', 'ET_WIRTSZWG_STP__22': 'wz_DE',
                                'ET_WIRTSZWG_STP__23': 'wz_F', 'ET_WIRTSZWG_STP__31': 'wz_G_I', 'ET_WIRTSZWG_STP__32': 'wz_H_J',
                                'ET_WIRTSZWG_STP__33': 'wz_K', 'ET_WIRTSZWG_STP__34': 'wz_L_N', 'ET_WIRTSZWG_STP__35': 'wz_O',
                                'ET_WIRTSZWG_STP__36': 'wz_P_U'},
    'CSV-Klassenstufe': {'SCHUELER_KLSS_STP': 'schueler'}})
ET_ALTER = [15, 20, 30, 40, 50, 60, 68]   # untere Grenzen der Altersklassen (Erwerbstätige)
# Altersgruppen der Regionaltabelle (Alter_infr__01..11), untere Grenzen in Jahren
ALTER_GRUPPEN = [0, 3, 6, 10, 16, 19, 25, 40, 60, 67, 75]


def holen(roh, datei):
    p = roh / datei
    if not p.exists():
        print('lade', BASIS + datei, flush=True)
        urllib.request.urlretrieve(BASIS + datei, p)
    return p


def _csv_aus_archiv(pfad):
    """Die 100-m-Datei aus dem Archiv; Destatis liefert manche .zip als 7-Zip-Archiv aus."""
    ist100 = lambda n: n.endswith('.csv') and '100m-Gitter' in n
    if zipfile.is_zipfile(pfad):
        with zipfile.ZipFile(pfad) as zf: return zf.read(next(n for n in zf.namelist() if ist100(n)))
    import py7zr, tempfile
    with py7zr.SevenZipFile(pfad) as z, tempfile.TemporaryDirectory() as tmp:
        name = next(n for n in z.getnames() if ist100(n))
        z.extract(path=tmp, targets=[name])
        return (Path(tmp) / name).read_bytes()


def gitter(roh, nur=None):
    ZIEL.mkdir(parents=True, exist_ok=True)
    for merkmal, (datei, umben) in GITTER.items():
        if nur and merkmal not in nur: continue
        roh_csv = _csv_aus_archiv(holen(roh, datei))
        kopf = roh_csv[:roh_csv.index(b'\n')].decode('utf-8-sig').strip().split(';')
        # alles als Text lesen: Dezimalkomma in Quoten und Mieten, Tausenderpunkt in großen Zählwerten (1.487)
        t = pcsv.read_csv(io.BytesIO(roh_csv), parse_options=pcsv.ParseOptions(delimiter=';'),
                          convert_options=pcsv.ConvertOptions(null_values=['–', '-', '.', ''], strings_can_be_null=True,
                                                              column_types={k: pa.string() for k in kopf}))
        ne = pc.extract_regex(t.column(0), r'N(?P<n>\d+)E(?P<e>\d+)')   # CRS3035RES100mN2689100E4337000
        spalten = {'n': pc.cast(pc.struct_field(ne, 'n'), pa.int32()), 'e': pc.cast(pc.struct_field(ne, 'e'), pa.int32())}
        for k in t.column_names[1:]:
            if k == 'werterlaeuternde_Zeichen' or k.startswith(('x_mp', 'y_mp')): continue
            c = t.column(k)
            if k in KOMMA: spalten[umben.get(k, k)] = pc.cast(pc.replace_substring(c, ',', '.'), pa.float32())
            else:   # Zählwerte: Tausendertrennung je nach Datei mit Punkt oder Komma (Baujahr: 1,487)
                spalten[umben.get(k, k)] = pc.cast(pc.replace_substring_regex(c, r'[.,]', ''), pa.int32())
        out = pa.table(spalten).replace_schema_metadata({'quelle': QUELLE, 'url': BASIS + datei, 'stand': STAND, 'crs': 'EPSG:3035',
                                                          'zelle': 'Ecke unten links, 100 m', 'hinweis': 'Cell-Key-Methode; gesperrt = null'})
        pq.write_table(out, ZIEL / f'gitter_{merkmal}.parquet', compression='zstd')
        print(f'gitter_{merkmal}.parquet', out.num_rows, 'Zellen', out.column_names[2:])


def _blatt(roh, datei, blatt):
    import openpyxl
    ws = openpyxl.load_workbook(holen(roh, datei), read_only=True)[blatt]
    ws.reset_dimensions()
    zeilen = list(ws.iter_rows(values_only=True))
    return zeilen[0], zeilen[1:]


def gemeinden(roh):
    daten = {}
    for teil, (datei, blatt, umben) in TABELLEN.items():
        kopf, zeilen = _blatt(roh, datei, blatt)
        for z in zeilen:
            if not z or not z[1] or len(str(z[1])) != 12: continue   # nur Gemeinden (ARS 12-stellig)
            ars = str(z[1]); ags = ars[:5] + ars[9:]
            d = daten.setdefault(ags, {'ags': ags, 'name': z[2]})
            for k, v in zip(kopf[4:], z[4:]):
                if k is None: continue
                for alt, neu in umben.items():
                    if k.startswith(alt): k = neu + k[len(alt):]; break
                try: d[k] = int(v)
                except (TypeError, ValueError): d[k] = None
    spalten = sorted({k for d in daten.values() for k in d} - {'ags', 'name'})
    t = pa.table({'ags': [d['ags'] for d in daten.values()], 'name': [d['name'] for d in daten.values()],
                  **{k: pa.array([d.get(k) for d in daten.values()], pa.int32()) for k in spalten}})
    t = t.replace_schema_metadata({'quelle': QUELLE + ', Regionaltabellen', 'url': BASIS, 'stand': STAND,
                                   'alter_gruppen_untergrenze': ','.join(map(str, ALTER_GRUPPEN))})
    ZIEL.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, ZIEL / 'gemeinden.parquet', compression='zstd')
    print('gemeinden.parquet', t.num_rows, 'Gemeinden')


def erwerb(roh):
    """Erwerbsstatus, Erwerbstätige nach Alter und Wirtschaftszweig je Gemeinde (ab 10 000 Einwohnern) und Kreis
    -> erwerb.parquet (ars, ebene, name, Spalten wie ERWERB; fehlend = null)."""
    import openpyxl
    datei, blaetter = ERWERB
    wb = openpyxl.load_workbook(holen(roh, datei), read_only=True)
    daten = {}
    for blatt, spalten in blaetter.items():
        ws = wb[blatt]; ws.reset_dimensions()
        zeilen = ws.iter_rows(values_only=True); kopf = next(zeilen)
        idx = {k: kopf.index(k) for k in spalten if k in kopf}
        for z in zeilen:
            if not z or not z[1]: continue
            ars = str(z[1]); ebene = 'gemeinde' if len(ars) == 12 else 'kreis' if len(ars) == 5 else None
            if not ebene: continue
            d = daten.setdefault(ars, {'ars': ars, 'ags': ars[:5] + ars[9:] if ebene == 'gemeinde' else ars, 'ebene': ebene, 'name': z[2]})
            for k, i in idx.items():
                try: d[spalten[k]] = int(z[i])
                except (TypeError, ValueError): d[spalten[k]] = None
    alle = [v for bl in blaetter.values() for v in bl.values()]
    t = pa.table({'ars': [d['ars'] for d in daten.values()], 'ags': [d['ags'] for d in daten.values()], 'ebene': [d['ebene'] for d in daten.values()],
                  'name': [d['name'] for d in daten.values()], **{k: pa.array([d.get(k) for d in daten.values()], pa.int32()) for k in alle}})
    t = t.replace_schema_metadata({'quelle': QUELLE + ', Regionaltabelle Bildung und Erwerbstätigkeit (Haushaltsstichprobe)', 'url': BASIS + datei,
                                   'stand': STAND, 'et_alter_untergrenze': ','.join(map(str, ET_ALTER)),
                                   'hinweis': 'hochgerechnet, auf 10 gerundet; Gemeinden nur ab 10 000 Einwohnern, sonst Kreis verwenden; '
                                              'ohne Gemeinschaftsunterkünfte; Wirtschaftszweig am Wohnort'})
    ZIEL.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, ZIEL / 'erwerb.parquet', compression='zstd')
    print('erwerb.parquet', t.num_rows, 'Gebiete')


if __name__ == '__main__':
    roh = Path(sys.argv[1]); roh.mkdir(parents=True, exist_ok=True)
    for w in sys.argv[2:] or ['gitter', 'gemeinden', 'erwerb']:
        name, _, arg = w.partition(':')
        globals()[name](roh, *([arg.split(',')] if arg else []))
