"""Nationale Grunddaten Deutschland aufbereiten: Zensus 2022 (Stichtag 15.05.2022), Statistisches Bundesamt, dl-de/by-2-0.

    python -m stadtsim.national_de <rohordner> [gitter] [gemeinden]

Ergebnis unter staedte/_national/DE/ (nicht im Repo, zu groß; mit diesem Befehl neu erzeugbar):

gitter     100-m-Gitter ETRS89-LAEA, je Merkmal eine Datei gitter_<merkmal>.parquet mit n, e (Ecke unten links, EPSG:3035)
           und den Spalten des Zensus. Gesperrte Felder ("–") sind leer (null).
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
}
TABELLEN = {   # Datei, Blatt, Spalten-Umbenennung (Präfix-Ersetzung)
    'bevoelkerung': ('Regionaltabelle_Bevoelkerung.xlsx', 'CSV-Einwohnerzahl', {'EWZ': 'einwohner'}),
    'demografie': ('Regionaltabelle_Demografie.xlsx', 'CSV-Demografie',
                   {'0_Insgesamt_': 'einwohner_demografie', 'GESCHLECHT__1': 'maennlich', 'GESCHLECHT__2': 'weiblich', 'Alter_infr__': 'alter_'}),
    'haushalte': ('Regionaltabelle_Haushalte.xlsx', 'CSV-Haushalte', {'0_Insgesamt_': 'hh_insgesamt', 'HH_SIZE_NAT__': 'hh_groesse_', 'HHTYP_FAM__': 'hh_typ_'}),
}
# Altersgruppen der Regionaltabelle (Alter_infr__01..11), untere Grenzen in Jahren
ALTER_GRUPPEN = [0, 3, 6, 10, 16, 19, 25, 40, 60, 67, 75]


def holen(roh, datei):
    p = roh / datei
    if not p.exists():
        print('lade', BASIS + datei, flush=True)
        urllib.request.urlretrieve(BASIS + datei, p)
    return p


def gitter(roh):
    ZIEL.mkdir(parents=True, exist_ok=True)
    for merkmal, (datei, umben) in GITTER.items():
        with zipfile.ZipFile(holen(roh, datei)) as zf:
            name = next(n for n in zf.namelist() if n.endswith('100m-Gitter.csv'))
            roh_csv = zf.read(name)
        t = pcsv.read_csv(io.BytesIO(roh_csv), parse_options=pcsv.ParseOptions(delimiter=';'),
                          convert_options=pcsv.ConvertOptions(null_values=['–', '-', '.', ''], strings_can_be_null=True,
                                                              decimal_point=','))
        ne = pc.extract_regex(t.column(0), r'N(?P<n>\d+)E(?P<e>\d+)')   # CRS3035RES100mN2689100E4337000
        spalten = {'n': pc.cast(pc.struct_field(ne, 'n'), pa.int32()), 'e': pc.cast(pc.struct_field(ne, 'e'), pa.int32())}
        for k in t.column_names[3:]:
            if k == 'werterlaeuternde_Zeichen': continue
            c = t.column(k)
            if pa.types.is_string(c.type): c = pc.cast(c, pa.float32())
            spalten[umben.get(k, k)] = pc.cast(c, pa.float32() if k == 'durchschnMieteQM' else pa.int32())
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


if __name__ == '__main__':
    roh = Path(sys.argv[1]); roh.mkdir(parents=True, exist_ok=True)
    for w in sys.argv[2:] or ['gitter', 'gemeinden']: globals()[w](roh)
