"""Kommandozeile.

    python -m stadtsim bauen <stadt> [--nur SCHRITT ...] [--neu]   Schritte ausführen, deren Eingaben sich geändert haben
    python -m stadtsim pruefen <stadt> [--speichern]             Prüfwerte mit pruefwerte.json vergleichen
    python -m stadtsim schritte <stadt>                          Schritte, Eingaben, Ausgaben und Stand anzeigen
    python -m stadtsim guete <stadt>                             Gütetabelle (GUETE.md): Herkunft und Güte jeder Ebene

<stadt> ist der Name eines Ordners unter staedte/ oder ein Pfad zu einem Stadtordner.

Jeder Schritt läuft nur, wenn sich eine Eingabe, das Stadtprofil oder sein Code geändert hat (Prüfsummen,
festgehalten in manifest.json). Fehlen Rohdaten, die nicht im Repo liegen, bleibt die vorhandene Ausgabe stehen.
Das Manifest nennt für jede Ausgabe die Prüfsummen aller Eingaben, auch der Rohdaten. So lässt sich jeder
Datenstand nachvollziehen (Plan, Abschnitt 7).
"""
import argparse, datetime, hashlib, json, subprocess, sys, time, urllib.request
from pathlib import Path
from stadtsim.profil import lade, WURZEL, STAEDTE

CODE = Path(__file__).resolve().parent


def schritte(P):
    """(Name, Modul-Argumente, Eingaben, Ausgaben, Art). Pfade relativ zum Stadtordner.
    Art: 'laden' = nur wenn die Ausgabe fehlt (Download), 'rechnen' = wenn sich Eingaben ändern,
    'wenn_vorhanden' = wie 'rechnen', aber ohne Eingaben still übersprungen (z. B. ohne Fahrplan)."""
    q = P['quellen']
    pbf, bld, poi, lu = q['osm_pbf'], 'roh/osm/bld.json', 'roh/osm/poi.json', 'roh/osm/lu.json'
    ln, geb = 'roh/tiris/landnutzung.geojson', 'roh/tiris/gebaeude.geojson'
    d = lambda n: 'daten/' + n
    out = [('osm_laden', None, [], [pbf], 'laden')]
    out += [('gtfs_laden:' + Path(g).stem, None, [], [g], 'laden') for g in q.get('gtfs', [])]
    if P.cfg.get('region') == 'AT-7':
        out += [('tiris_landnutzung', ['tiris', 'landnutzung'], [], [ln], 'laden'),
                ('tiris_gebaeude', ['tiris', 'gebaeude'], [], [geb], 'laden')]
    if P['gebiet'].get('grenzen'):   # Grenzen aus OSM; sonst gilt die Datei im Repo
        out += [('grenzen', ['grenzen'], [pbf], [d('boundaries.geojson')], 'rechnen'),
                ('statistik', ['statistik'], [d('boundaries.geojson')], [d('gemeinden_statistik.json')], 'rechnen')]
    # Bevölkerung: nationale Grunddaten der Länder, die im Gebiet liegen (staedte/_national/<land>/, Aufbereitung mit
    # python -m stadtsim.national_at bzw. national_de)
    laender = {P.cfg.get('land')}
    if P.daten('boundaries.geojson').exists():
        for f in P.json('daten', 'boundaries.geojson')['features']:
            k = f['properties'].get('gkz') or ''
            laender.add({5: 'AT', 8: 'DE'}.get(len(k)))
    nat = {'AT': ['bevoelkerung_100m.parquet', 'alter_geschlecht.parquet', 'haushalte_bundesland.parquet', 'statistik_austria_gemtab.csv'],
           'DE': ['gitter_' + m + '.parquet' for m in ('einwohner', 'alter', 'haushalte', 'gebaeude_wohnungen', 'wohnungen_typ', 'miete', 'wohnflaeche')]
                 + ['gemeinden.parquet']}
    # Umlandzonen (stadtsim.umland) lesen die Bevölkerungsraster beider Länder, soweit vorhanden
    umland_raster = ['?' + str(STAEDTE / '_national' / l / n) for l, n in (('AT', 'bevoelkerung_100m.parquet'), ('DE', 'gitter_einwohner.parquet'))]
    nat_ein = [str(STAEDTE / '_national' / l / n) for l in sorted(x for x in laender if x in nat) for n in nat[l]]
    out += [('bevoelkerung', ['bevoelkerung'], [d('boundaries.geojson'), '?' + q['gemeinden_statistik']] + nat_ein,
             [d('bevoelkerung_raster.parquet'), d('bevoelkerung_gemeinden.json')], 'rechnen'),
            ('arbeitsmarkt', ['arbeitsmarkt'], [d('bevoelkerung_gemeinden.json')]
             + [str(STAEDTE / '_national' / l / n) for l, n in (('AT', 'statistik_austria_gemtab.csv'), ('AT', 'erwerbsquoten.parquet'),
                                                                ('AT', 'branchen.parquet'), ('DE', 'erwerb.parquet')) if l in laender],
             [d('arbeitsmarkt.json')], 'rechnen')]
    nl, ng = 'roh/norm/landnutzung.geojson', 'roh/norm/gebaeude.geojson'
    tir = P.cfg.get('region') == 'AT-7'
    out += [
        ('osm', ['osm'], [pbf], [bld, poi, lu], 'rechnen'),
        ('orte', ['orte'], [pbf], [d('orte.json')], 'rechnen'),
        ('widmung', ['widmung'], list(q.get('widmung_roh', [])) or ['roh/widmung/*'], [d('widmung.geojson')], 'wenn_vorhanden'),
        ('tagesgang', ['tagesgang'], [q.get('zaehl_xlsx', 'roh/zaehlstellen.xlsx'), 'zaehlstellen.toml'], [d('profiles.json')], 'wenn_vorhanden'),
        ('osm_strassen', ['osm_linien', 'strassen'], [pbf], ['roh/strassen.json'], 'rechnen'),
        ('osm_barrieren', ['osm_linien', 'barrieren'], [pbf], ['roh/barrieren.json'], 'rechnen'),
        ('zaehlstellen', ['zaehlstellen'], ['roh/strassen.json', d('profiles.json'), 'zaehlstellen.toml'], [d('traffic.json')], 'wenn_vorhanden'),
        ('lines', ['lines'], ['roh/barrieren.json', d('boundaries.geojson')], [d('lines.geojson')], 'rechnen'),
        ('heat', ['heat'], [bld, poi, lu, '?' + d('widmung.geojson')], [d('heat.json')], 'rechnen'),
        ('verkehr', ['verkehr'], [pbf, bld, poi, '?' + d('traffic.json'), '?' + d('profiles.json'), '?' + q['gemeinden_statistik'], d('boundaries.geojson')],
         [d('netz.json')], 'rechnen'),
        ('doerfer', ['doerfer'], [q.get('nachbarn_overpass', 'daten/nachbarn_osm.json'), lu, d('boundaries.geojson'), 'inhalte.json', 'texte.toml'], [d('doerfer.json')], 'wenn_vorhanden'),
        ('normieren_landnutzung', ['normieren', 'landnutzung'], ([ln] if tir else [pbf, bld, d('boundaries.geojson')]), [nl], 'rechnen'),
        ('normieren_gebaeude', ['normieren', 'gebaeude'], ([geb] if tir else [bld, d('boundaries.geojson')]), [ng], 'rechnen'),
        ('bloecke', ['bloecke'], [nl, ng, '?' + d('widmung.geojson'), lu, poi, d('netz.json'), d('lines.geojson'), d('boundaries.geojson')],
         [d('bloecke.geojson')], 'rechnen'),
        ('inseln', ['inseln'], [d('bloecke.geojson'), lu, poi, '?inhalte.json', d('orte.json'), d('netz.json'), d('heat.json'), d('boundaries.geojson')],
         [d('flaechen.json'), d('flaechen_wohnen.json')], 'rechnen'),
        ('erreichbarkeit', ['erreichbarkeit'], [pbf, d('flaechen.json')] + ['?' + g for g in q.get('gtfs', [])], [d('erreichbarkeit.json')], 'rechnen'),
        ('oev_stichprobe', ['oev_stichprobe'], [pbf] + (list(q.get('gtfs', [])) or ['roh/gtfs/*']), [d('oev_stichprobe.json')], 'wenn_vorhanden'),
        ('gebaeude', ['gebaeude'], [ng, d('flaechen.json'), d('flaechen_wohnen.json'), bld, poi], [d('gebaeude.parquet')], 'rechnen'),
        ('wohnungen', ['wohnungen'], [lu, d('gebaeude.parquet'), d('bevoelkerung_raster.parquet'), d('bevoelkerung_gemeinden.json')]
         + ([str(STAEDTE / '_national' / 'AT' / n) for n in ('wohnungen_bezirk.parquet', 'gebaeude_bezirk.parquet')] if 'AT' in laender else []),
         [d('gebaeude_wohnen.parquet'), d('wohnungen_pruefung.json')], 'rechnen'),
        ('osm_betriebe', ['osm_betriebe'], [pbf, str(CODE / 'vorgaben' / 'betriebe.toml')], [d('osm_betriebe.json')], 'rechnen'),
        ('betriebe', ['betriebe'], [lu, d('osm_betriebe.json'), d('gebaeude.parquet'), d('gebaeude_wohnen.parquet'), d('arbeitsmarkt.json'),
         d('bevoelkerung_gemeinden.json'), d('boundaries.geojson'), str(CODE / 'vorgaben' / 'betriebe.toml')],
         [d('betriebe.parquet'), d('betriebe_pruefung.json')], 'rechnen'),
        ('synthese', ['synthese'], [d('bevoelkerung_gemeinden.json'), d('bevoelkerung_raster.parquet'), d('gebaeude_wohnen.parquet'),
         d('gebaeude.parquet'), d('boundaries.geojson')]
         + (['?' + str(STAEDTE / '_national' / 'DE' / ('gitter_' + n + '.parquet')) for n in ('hh_typ', 'haushalte')] if P.cfg.get('land') == 'DE' else []),
         [d('haushalte.parquet'), d('personen.parquet'), d('synthese_pruefung.json')], 'rechnen'),
        ('arbeit', ['arbeit'], [d('personen.parquet'), d('haushalte.parquet'), d('gebaeude.parquet'), d('betriebe.parquet'), d('arbeitsmarkt.json'),
         str(CODE / 'vorgaben' / 'betriebe.toml')], [d('personen_arbeit.parquet'), d('betriebe_besetzung.parquet'), d('arbeit_pruefung.json')], 'rechnen'),
        ('plaene', ['plaene'], [d('personen.parquet'), d('personen_arbeit.parquet'), d('gebaeude.parquet'), d('gebaeude_wohnen.parquet'),
         d('betriebe.parquet'), d('betriebe_besetzung.parquet'), str(CODE / 'vorgaben' / 'mobilitaet.toml')],
         [d('plaene.parquet'), d('plaene_pruefung.json')], 'rechnen'),
        ('reisezeiten', ['reisezeiten'], [pbf, d('plaene.parquet'), str(CODE / 'vorgaben' / 'mobilitaet.toml')] + ['?' + g for g in q.get('gtfs', [])],
         [d('reisezeiten.npz')], 'rechnen'),
        ('verkehrsmittel', ['verkehrsmittel'], [d('plaene.parquet'), d('personen.parquet'), d('haushalte.parquet'), d('reisezeiten.npz'),
         str(CODE / 'vorgaben' / 'mobilitaet.toml')], [d('wege.parquet'), d('haushalte_pkw.parquet'), d('verkehrsmittel_pruefung.json')], 'rechnen'),
        ('strassennetz', ['strassennetz'], [pbf, str(CODE / 'vorgaben' / 'verkehr.toml')], [d('strassen_knoten.parquet'), d('strassen_links.parquet')], 'rechnen'),
        ('kfz_nachfrage', ['kfz_nachfrage'], [d('wege.parquet'), d('strassen_knoten.parquet'), d('strassen_links.parquet'),
         str(CODE / 'vorgaben' / 'verkehr.toml'), str(CODE / 'umland.py'), str(CODE / 'anbindung.py')] + umland_raster, [d('kfz_fahrten.parquet')], 'rechnen'),
        ('umland_nachfrage', ['umland_nachfrage'], [str(CODE / 'vorgaben' / 'mobilitaet.toml'), d('plaene.parquet'), d('personen.parquet'), d('betriebe.parquet'), d('gebaeude.parquet'),
         d('gebaeude_wohnen.parquet'), d('strassen_knoten.parquet'), d('strassen_links.parquet'), str(CODE / 'vorgaben' / 'verkehr.toml'),
         str(CODE / 'umland.py'), str(CODE / 'anbindung.py')] + umland_raster,
         [d('kfz_umland.parquet'), d('umland_pruefung.json')], 'rechnen'),
        ('wirtschaftsverkehr', ['wirtschaftsverkehr'], [d('betriebe.parquet'), d('gebaeude.parquet'), d('gebaeude_wohnen.parquet'),
         d('strassen_knoten.parquet'), d('strassen_links.parquet'), str(CODE / 'vorgaben' / 'verkehr.toml'), str(CODE / 'umland.py'),
         str(CODE / 'anbindung.py')] + umland_raster, [d('kfz_wirtschaft.parquet'), d('wirtschaftsverkehr_pruefung.json')], 'rechnen'),
        ('touristen', ['touristen'], [d('betriebe.parquet'), d('strassen_knoten.parquet'), d('strassen_links.parquet'), '?' + str(P.pfad('tourismus.toml')),
         str(CODE / 'vorgaben' / 'verkehr.toml'), str(CODE / 'vorgaben' / 'mobilitaet.toml'), str(CODE / 'umland.py'), str(CODE / 'anbindung.py')]
         + umland_raster, [d('kfz_touristen.parquet'), d('touristen_pruefung.json')], 'rechnen'),
        ('gebaeude_info', ['gebaeude_info'], [d('gebaeude.parquet'), d('gebaeude_wohnen.parquet'), d('betriebe.parquet'), d('strassen_links.parquet'),
         bld, poi, lu, str(CODE / 'vorgaben' / 'gebaeude.toml')], [d('gebaeude_info.parquet')], 'rechnen'),
        ('wirtschaft', ['wirtschaft'], [d('betriebe.parquet'), d('plaene.parquet'), d('personen.parquet'), '?' + d('umland_pruefung.json'),
         '?' + str(P.pfad('tourismus.toml')), '?' + d('boundaries.geojson'), str(CODE / 'vorgaben' / 'wirtschaft.toml'), str(CODE / 'vorgaben' / 'verkehr.toml')]
         + [str(STAEDTE / '_national' / 'AT' / n) for n in ('io_tabelle.parquet', 'vgr_branchen.parquet', 'konsum_coicop.parquet', 'branchen.parquet',
                                                            'alter_geschlecht.parquet')]
         + ['?' + str(STAEDTE / '_national' / 'AT' / n) for n in ('gemeinden_finanzen.parquet', 'statistik_austria_gemtab.csv', 'lse_abteilungen.parquet',
                                                                  'lse_nuts3.parquet', 'naechtigungen.parquet')] + ['?stichproben.toml'],
         [d('betriebe_bilanz.parquet'), d('wirtschaft.json')], 'rechnen'),
        ('lieferverkehr', ['lieferverkehr'], [d('betriebe.parquet'), d('betriebe_bilanz.parquet'), d('strassen_knoten.parquet'), d('strassen_links.parquet'),
         str(CODE / 'vorgaben' / 'wirtschaft.toml'), str(CODE / 'vorgaben' / 'verkehr.toml'), str(CODE / 'umland.py'), str(CODE / 'anbindung.py')]
         + [str(STAEDTE / '_national' / 'AT' / n) for n in ('gueterverkehr.parquet', 'io_tabelle.parquet', 'vgr_branchen.parquet')] + umland_raster,
         [d('kfz_lkw.parquet'), d('lieferverkehr_pruefung.json')], 'rechnen'),
        ('busse', ['busse'], [d('strassen_knoten.parquet'), d('strassen_links.parquet'), str(CODE / 'vorgaben' / 'verkehr.toml'), str(CODE / 'r5.py')]
         + ['?' + g for g in q.get('gtfs', [])], [d('kfz_bus.parquet'), d('busse_pruefung.json')], 'rechnen'),
        ('verkehr_sim', ['verkehr_sim'], [d('strassen_knoten.parquet'), d('strassen_links.parquet'), d('kfz_fahrten.parquet'), '?' + d('kfz_umland.parquet'),
         '?' + d('kfz_wirtschaft.parquet'), '?' + d('kfz_touristen.parquet'), '?' + d('kfz_lkw.parquet'), '?' + d('kfz_bus.parquet'),
         '?' + d('traffic.json'), str(CODE / 'vorgaben' / 'verkehr.toml'), str(WURZEL / 'kern' / 'crates' / 'kern' / 'src' / 'verkehr.rs'),
         str(WURZEL / 'kern' / 'crates' / 'kern' / 'src' / 'bin' / 'verkehr.rs')],
         [d('verkehr_sim.parquet'), d('verkehr_pruefung.json'), d('kfz_routen.parquet')], 'rechnen'),
        ('wohnungsmarkt', ['wohnungsmarkt'], [d('gebaeude.parquet'), d('gebaeude_wohnen.parquet'), d('haushalte.parquet'), d('betriebe.parquet'),
         d('boundaries.geojson'), '?' + q['gemeinden_statistik'], d('reisezeiten.npz'), '?' + d('verkehr_sim.parquet'), d('strassen_links.parquet'),
         bld, 'roh/norm/landnutzung.geojson', str(CODE / 'vorgaben' / 'wohnungsmarkt.toml'), str(CODE / 'vorgaben' / 'gebaeude.toml'),
         str(CODE / 'vorgaben' / 'mobilitaet.toml')]
         + [str(STAEDTE / '_national' / 'AT' / 'mieten.parquet')]
         + ([str(STAEDTE / '_national' / 'AT' / n) for n in ('bauperiode.parquet', 'rechtsverhaeltnis.parquet', 'rechtsverhaeltnis_1_2_whg.parquet',
                                                             'rechtsverhaeltnis_3_whg.parquet', 'immo_wohnungen.parquet', 'immo_haeuser.parquet',
                                                             'immo_baugrund.parquet')] if P.cfg.get('land') == 'AT' else
            [str(STAEDTE / '_national' / 'DE' / ('gitter_' + n + '.parquet')) for n in ('baujahr', 'eigentum', 'miete', 'leerstand')]),
         [d('wohnungen.parquet'), d('gebaeude_markt.parquet'), d('wohnungsmarkt.json')], 'wenn_vorhanden'),
        ('umzuege', ['umzuege'], [d('wohnungen.parquet'), d('gebaeude_markt.parquet'), d('gebaeude.parquet'), d('haushalte.parquet'),
         d('personen.parquet'), d('personen_arbeit.parquet'), d('betriebe.parquet'), '?' + d('betriebe_bilanz.parquet'), '?' + q['gemeinden_statistik'],
         str(CODE / 'vorgaben' / 'wohnungsmarkt.toml'), str(STAEDTE / '_national' / 'AT' / 'mietdauer.parquet'),
         '?' + str(STAEDTE / '_national' / 'AT' / 'binnenwanderung.parquet'), str(WURZEL / 'kern' / 'crates' / 'kern' / 'src' / 'wohnen.rs'),
         str(WURZEL / 'kern' / 'crates' / 'kern' / 'src' / 'bin' / 'wohnen.rs')],
         [d('umzuege.parquet'), d('wohnungen_ende.parquet'), d('umzuege_pruefung.json')], 'wenn_vorhanden'),
        ('stichproben', ['stichproben'], [d('gebaeude.parquet'), d('gebaeude_wohnen.parquet'), d('haushalte.parquet'), d('personen.parquet'),
         d('boundaries.geojson'), bld, '?stichproben.toml']
         + ([str(STAEDTE / '_national' / 'DE' / ('gitter_' + n + '.parquet')) for n in ('hh_typ', 'anteil_u18')] if P.cfg.get('land') == 'DE' else []),
         [d('stichproben_bevoelkerung.json')], 'wenn_vorhanden'),
        ('guete', ['guete_schritt'], [d('boundaries.geojson'), d('netz.json'), d('flaechen.json'), '?' + d('erreichbarkeit.json'),
         '?' + d('oev_stichprobe.json'), '?' + d('herkunft.json'), '?' + q['gemeinden_statistik'],
         '?' + d('bevoelkerung_gemeinden.json'), '?' + d('wohnungen_pruefung.json'), '?' + d('synthese_pruefung.json'), '?' + d('wirtschaftsverkehr_pruefung.json'), '?' + d('touristen_pruefung.json'), '?' + d('wirtschaft.json'), '?' + d('lieferverkehr_pruefung.json'), '?' + d('busse_pruefung.json'),
         '?' + d('betriebe_pruefung.json'), '?' + d('arbeit_pruefung.json'), '?' + d('verkehrsmittel_pruefung.json'), '?' + d('verkehr_pruefung.json'), '?' + d('wohnungsmarkt.json'), '?' + d('umzuege_pruefung.json'), '?' + d('stichproben_bevoelkerung.json')], [d('guete.json'), 'GUETE.md'], 'rechnen'),
        ('export', ['export'], [d('gebaeude.parquet'), '?' + d('gebaeude_wohnen.parquet'), '?' + d('haushalte.parquet'), '?' + d('personen.parquet'),
         '?' + d('betriebe.parquet'), '?' + d('betriebe_besetzung.parquet'), '?' + d('personen_arbeit.parquet'), '?' + d('arbeit_pruefung.json'),
         '?' + d('synthese_pruefung.json'), d('flaechen.json'), d('flaechen_wohnen.json'), d('guete.json'), d('boundaries.geojson'),
         d('lines.geojson'), d('heat.json'), d('netz.json'), '?' + d('widmung.geojson'), '?' + d('traffic.json'), '?' + d('erreichbarkeit.json'),
         '?' + d('strassen_links.parquet'), '?' + d('verkehr_sim.parquet'), '?' + d('verkehr_pruefung.json'), '?' + d('kfz_routen.parquet'),
         '?' + d('betriebe_bilanz.parquet'), '?' + d('wirtschaft.json'), '?' + d('gebaeude_info.parquet'), str(CODE / 'vorgaben' / 'gebaeude.toml'),
         '?' + d('reisezeiten.npz'), str(CODE / 'erreichbarkeit_export.py'), pbf, str(CODE / 'wegenetz.py'), '?' + d('gebaeude_markt.parquet'), '?' + d('wohnungen.parquet'),
         '?' + d('wohnungsmarkt.json'), '?' + d('umzuege.parquet'), '?' + d('umzuege_pruefung.json'),
         str(CODE / 'verkehrsfluss.py')],
         ['modell/modell.json', 'modell/gebaeude.parquet', 'modell/gebaeude.pmtiles'], 'rechnen'),
        ('seite', ['seite'], [d(n) for n in ('boundaries.geojson', 'lines.geojson', 'heat.json', 'netz.json', 'flaechen.json', 'flaechen_wohnen.json')]
         + ['?' + d(n) for n in ('traffic.json', 'doerfer.json', 'widmung.geojson', 'erreichbarkeit.json')]
         + ['?' + q['gemeinden_statistik'], '?inhalte.json', '?texte.toml'],
         [P['seite']['ausgabe']], 'rechnen'),
    ]
    return out


def sha(p, _cache={}):
    p = Path(p); k = (p, p.stat().st_mtime_ns, p.stat().st_size)
    if k not in _cache:
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
        _cache[k] = h.hexdigest()
    return _cache[k]


def commit():
    try:
        r = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=WURZEL, capture_output=True, text=True)
        d = subprocess.run(['git', 'status', '--porcelain', '--', 'stadtsim', 'staedte/_vorgaben.toml'], cwd=WURZEL, capture_output=True, text=True)
        return r.stdout.strip() + ('+lokal' if d.stdout.strip() else '')
    except OSError:
        return ''


def _lade_manifest(P):
    p = P.pfad('manifest.json')
    return json.load(open(p, encoding='utf8')) if p.exists() else {'stadt': P.id, 'schritte': {}}


def _rel(P, p):
    p = Path(p).resolve()
    for basis, vor in ((P.ordner, ''), (WURZEL, '/')):
        try: return vor + p.relative_to(basis).as_posix()
        except ValueError: pass
    return str(p)


def _schluessel(P, modul, eing):
    """Prüfsummen von Eingaben, Stadtprofil und Code eines Schritts."""
    s = {_rel(P, P.pfad(e)): sha(P.pfad(e)) for e in eing}
    for f in (P.pfad('stadt.toml'), STAEDTE / '_vorgaben.toml', CODE / 'profil.py'):
        s[_rel(P, f)] = sha(f)
    if modul:
        s[_rel(P, CODE / 'schritte' / (modul[0] + '.py'))] = sha(CODE / 'schritte' / (modul[0] + '.py'))
        if modul[0] == 'seite': s[_rel(P, CODE / 'vorlage.html')] = sha(CODE / 'vorlage.html')
        if modul[0] == 'guete_schritt': s[_rel(P, CODE / 'guete.py')] = sha(CODE / 'guete.py')   # eigentlicher Code der Gütetabelle
    return s


def bauen(P, nur=None, neu=False):
    man = _lade_manifest(P)
    for name, modul, eing, ausg, art in schritte(P):
        if nur and name not in nur: continue
        fehl_aus = [a for a in ausg if not P.pfad(a).exists()]
        if art == 'laden':
            if fehl_aus or (neu and nur):
                if name == 'osm_laden' or name.startswith('gtfs_laden'):
                    url = P['quellen'].get('osm_url') if name == 'osm_laden' else P['quellen'].get('gtfs_url', {}).get(ausg[0])
                    if not url:
                        print(f'– {name}: keine Download-Adresse im Stadtprofil ({ausg[0]} fehlt)'); continue
                    P.pfad(ausg[0]).parent.mkdir(parents=True, exist_ok=True)
                    print(f'▶ {name}: {url}', flush=True)
                    urllib.request.urlretrieve(url, P.pfad(ausg[0]))
                else:
                    print(f'▶ {name}', flush=True)
                    subprocess.run([sys.executable, '-m', 'stadtsim.schritte.' + modul[0], str(P.ordner)] + modul[1:], cwd=WURZEL, check=True)
                man['schritte'][name] = {'ausgaben': {_rel(P, P.pfad(a)): sha(P.pfad(a)) for a in ausg},
                                         'abgerufen': datetime.datetime.now().astimezone().isoformat(timespec='seconds')}
                if name == 'osm_laden': man['schritte'][name]['quelle'] = P['quellen'].get('osm_url')
                if name.startswith('gtfs_laden'): man['schritte'][name]['quelle'] = P['quellen']['gtfs_url'][ausg[0]]
            elif not fehl_aus and name not in man['schritte']:
                # schon vorhandene Rohdaten: Prüfsumme und Dateidatum festhalten
                man['schritte'][name] = {'ausgaben': {_rel(P, P.pfad(a)): sha(P.pfad(a)) for a in ausg},
                                         'abgerufen': datetime.datetime.fromtimestamp(P.pfad(ausg[0]).stat().st_mtime).astimezone().isoformat(timespec='seconds'),
                                         'hinweis': 'vorgefunden, nicht von stadtsim geladen'}
            continue
        eing = [e[1:] for e in eing if e.startswith('?') and P.pfad(e[1:]).exists()] + [e for e in eing if not e.startswith('?')]   # ?pfad = optional
        fehl_ein = [e for e in eing if '*' in e or not P.pfad(e).exists()]
        if fehl_ein and art == 'wenn_vorhanden':
            print(f'– {name}: übersprungen, Eingaben fehlen ({", ".join(fehl_ein)})'); continue
        if fehl_ein:
            if fehl_aus:
                raise SystemExit(f'✗ {name}: Eingaben fehlen ({", ".join(fehl_ein)}) und es gibt keine Ausgabe {", ".join(fehl_aus)}')
            print(f'– {name}: Eingaben fehlen ({", ".join(fehl_ein)}), vorhandene Ausgabe bleibt')
            continue
        key = _schluessel(P, modul, eing)
        alt = man['schritte'].get(name, {})
        aktuell = (not fehl_aus and alt.get('eingaben') == key
                   and all(alt.get('ausgaben', {}).get(_rel(P, P.pfad(a))) == sha(P.pfad(a)) for a in ausg))
        if aktuell and not neu:
            print(f'✓ {name}: aktuell'); continue
        print(f'▶ {name}', flush=True); t0 = time.time()
        subprocess.run([sys.executable, '-m', 'stadtsim.schritte.' + modul[0], str(P.ordner)] + modul[1:], cwd=WURZEL, check=True)
        man['schritte'][name] = {'eingaben': key, 'ausgaben': {_rel(P, P.pfad(a)): sha(P.pfad(a)) for a in ausg},
                                 'commit': commit(), 'sekunden': round(time.time() - t0, 1),
                                 'zeit': datetime.datetime.now().astimezone().isoformat(timespec='seconds')}
        json.dump(man, open(P.pfad('manifest.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    json.dump(man, open(P.pfad('manifest.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)


def zeigen(P):
    man = _lade_manifest(P)
    for name, modul, eing, ausg, art in schritte(P):
        st = 'fehlt' if any(not P.pfad(a).exists() for a in ausg) else (man['schritte'].get(name, {}).get('zeit') or man['schritte'].get(name, {}).get('abgerufen') or 'ohne Manifest')
        print(f'{name:18} {art:8} {st}')
        for e in eing: print(f'    ← {e}{"" if "*" not in e and P.pfad(e.lstrip("?")).exists() else "  (fehlt)"}')
        for a in ausg: print(f'    → {a}')


def main():
    ap = argparse.ArgumentParser(prog='stadtsim', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('befehl', choices=['bauen', 'pruefen', 'schritte', 'guete'])
    ap.add_argument('stadt')
    ap.add_argument('--nur', nargs='+', help='nur diese Schritte')
    ap.add_argument('--neu', action='store_true', help='auch aktuelle Schritte neu rechnen')
    ap.add_argument('--speichern', action='store_true', help='pruefen: aktuelle Werte als neue Referenz speichern')
    a = ap.parse_args()
    P = lade(a.stadt)
    if a.befehl == 'bauen': bauen(P, a.nur, a.neu)
    elif a.befehl == 'schritte': zeigen(P)
    elif a.befehl == 'guete':
        from stadtsim.guete import guete
        guete(a.stadt)
    else:
        from stadtsim.pruefen import pruefen
        sys.exit(0 if pruefen(P, a.speichern) else 1)


if __name__ == '__main__':
    main()
