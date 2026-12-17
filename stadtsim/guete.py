"""Gütetabelle einer Stadt: woher jede Ebene stammt und wie gut sie ist (Plan, Phase 1 und Abschnitt 7).

    python -m stadtsim guete <stadt>    ->  staedte/<stadt>/GUETE.md und daten/guete.json

Stufen: A = lokal/amtlich, B = national, C = global (Rückfall). Für den OSM-Rückfall der Landnutzung steht dabei, wie gut
er dort abschneidet, wo amtliche Daten zum Vergleich vorliegen (Innsbruck: daten/vergleich_osm_rueckfall.json).
"""
import json
from stadtsim.profil import lade, STAEDTE


def zeilen(P):
    D = lambda n: P.json('daten', n) if P.daten(n).exists() else None
    hk = D('herkunft.json') or {}
    z = []
    b = D('boundaries.geojson')
    if b:
        q = {f['properties'].get('quelle', 'Datei im Repo (amtlich/OSM, von Hand geprüft)') for f in b['features']}
        n = sum(f['properties']['kind'] == 'gemeinde' for f in b['features']); st = sum(f['properties']['kind'] == 'stadtteil' for f in b['features'])
        z.append(('Grenzen', ', '.join(sorted(q)), 'C' if q == {'OSM'} else 'A', f'{n} Gemeinden, {st} Stadtteile'))
    ln = hk.get('landnutzung')
    if ln:
        R = P.cfg.get('referenzstadt', {})
        ref = STAEDTE / R.get('ordner', '') / 'daten' / 'vergleich_osm_rueckfall.json'
        guete = ''
        if ln['stufe'].startswith('C') and ref.exists():
            v = json.load(open(ref, encoding='utf8'))['haupt']
            guete = (f"Rückfall in {R.get('name')} gegen amtliche Daten geprüft: {v['uebereinstimmung']:.0%} der Fläche gleich; IoU "
                     + ', '.join(f"{k} {x['iou']:.2f}" for k, x in v['kategorien'].items()))
        z.append(('Landnutzung (Inseln)', ln['quelle'], ln['stufe'][0], guete or f"{ln.get('flaechen')} Flächen"))
    gb = hk.get('gebaeude')
    if gb:
        z.append(('Gebäude und Höhen', gb['quelle'], gb['stufe'][0],
                  f"{gb['gebaeude']} Gebäude, Höhe bekannt bei {gb['anteil_hoehe_bekannt']:.0%} (Rest aus der Grundfläche geschätzt)"))
    w = D('widmung.geojson')
    z.append(('Flächenwidmung', 'amtlich' if w else '–', 'A' if w else '–',
              f"{len(w['features'])} Flächen" if w else 'keine; Konsum nur über die Geschäftsdichte erkannt'))
    s = D('gemeinden_statistik.json')
    if s is not None:
        gem = [f['properties']['name'] for f in b['features'] if f['properties']['kind'] == 'gemeinde'] if b else []
        fehlt = [g for g in gem if g not in s]
        qs = sorted({v.get('quelle', 'Statistik Austria').split(' (')[0] for v in s.values()})
        z.append(('Einwohner, Beschäftigte', ', '.join(qs) or '–', 'B' if 'Statistik Austria' in qs else 'C',
                  f"{len(gem) - len(fehlt)} von {len(gem)} Gemeinden" + (f" (ohne {', '.join(fehlt)})" if fehlt else '')))
    bg = D('bevoelkerung_gemeinden.json')
    if bg:
        g = bg['gemeinden']; qr = bg['quellen']
        ew = sum(x['einwohner'] for x in g.values()); er = sum(x['einwohner_raster'] for x in g.values())
        z.append(('Bevölkerung 100-m-Raster', '; '.join(f"{v['quelle'].split(',')[0]} ({v['stand']})" for v in qr.values()) or '–',
                  'A' if qr else '–', f"{er} Einwohner im Raster, {100 * (er - ew) / max(ew, 1):+.2f} % gegen die Gemeindezahlen"
                  + (f"; ohne Angaben: {', '.join(bg['ohne_angaben'])}" if bg['ohne_angaben'] else '')))
        at = [x for x in g.values() if x['land'] == 'AT']; de = [x for x in g.values() if x['land'] == 'DE']
        if at: z.append(('Alter × Geschlecht', 'Statistik Austria, Einzelaltersjahre je Gemeinde', 'A', f'{len(at)} Gemeinden'))
        if de: z.append(('Alter, Geschlecht', 'Zensus 2022, Gemeinde (getrennt) und 100-m-Gitter (5er-Gruppen)', 'A', f'{len(de)} Gemeinden'))
        if any('haushalte' in x for x in at):
            z.append(('Haushalte (AT)', 'Statistik Austria: Zahl je Gemeinde, Größen aus der Bundesland-Prognose auf die Gemeinde geneigt', 'B',
                      'Methode am Zensus 2022 (3 198 Gemeinden) geprüft: im Median 3,6 % der Haushalte in falscher Größenklasse, Großstädte 5–7 %'))
        if any('haushalte' in x for x in de):
            z.append(('Haushalte (DE)', 'Zensus 2022, Größe und Typ je Gemeinde, Größe je 100-m-Zelle', 'A', f"{sum(1 for x in de if 'haushalte' in x)} Gemeinden"))
    wp = D('wohnungen_pruefung.json')
    if wp:
        k = wp.get('kernstadt'); zg = wp.get('zensus_gebaeude_1_2_3plus')
        vgl = (f"; Kernstadt Gebäude mit 1/2/3+ Wohnungen {'/'.join(map(str, k['gebaeude_1_2_3plus']))}, Register {'/'.join(map(str, k['register_1_2_3plus']))}" if k else '') \
            + (f"; Gebäude 1/2/3+ {'/'.join(map(str, wp['gebaeude_1_2_3plus']))}, Zensus {'/'.join(map(str, zg))}" if zg else '')
        stufe = 'A' if any(h.startswith('zensus') for h in wp['herkunft_zellen']) else 'B'
        z.append(('Wohnungen und Einwohner je Gebäude', 'Raster dasymetrisch nach Wohn-BGF verteilt (OSM-Typ, Adressen, Inselnutzung)'
                  + (', Zensus-Gebäudeklassen je Zelle' if stufe == 'A' else ', Wohnungen aus Haushalten und Gebäude- und Wohnungszählung (Bezirk)'),
                  stufe + '/L', f"{wp['wohnungen']} Wohnungen (Soll {wp['wohnungen_soll']}) in {wp['gebaeude_mit_wohnungen']} Gebäuden" + vgl))
    sy = D('synthese_pruefung.json')
    if sy:
        z.append(('Synthetische Bevölkerung', 'iterative Haushaltsbildung nach Gargiulo et al. 2010 aus den Randverteilungen, '
                  f"Seed {sy['seed']}", 'L', f"{sy['personen']} Personen, {sy['haushalte']} Haushalte, {sy['anstalt']} in Anstalten; Abweichung "
                  f"Alter×Geschlecht {100 * sy['alter_geschlecht_abweichung']:.2f} %, Haushaltsgrößen {100 * sy['groessen_abweichung']:.2f} %, "
                  f"Personen je Gebäude {100 * sy['personen_je_gebaeude_abweichung']:.1f} %, je 100-m-Zelle {100 * sy.get('zellen_abweichung', 0):.1f} %"))
        z.append(('Bekannte Schwäche', 'Haushaltstypen', '–', 'Wohngemeinschaften sind in Universitätsstädten unterschätzt '
                  '(P(Typ | Größe) bundesweit geschätzt; Berlin: 1,7 % statt 4,3 % der Haushalte); Anstaltsbewohner sind bis Phase G '
                  'nach dem Restbedarf des Rasters auf Wohngebäude verteilt, nicht auf Heime'))
    bp = D('betriebe_pruefung.json')
    if bp:
        g = list(bp['gemeinden'].values())
        geschaetzt = [n for n, x in bp['gemeinden'].items() if not x['herkunft'].startswith('amtlich')]
        anteil_amtlich = sum(x['arbeitsplaetze'] for x in g if x['herkunft'].startswith('amtlich')) / max(sum(x['arbeitsplaetze'] for x in g), 1)
        amtlich = anteil_amtlich >= 0.5
        z.append(('Betriebe', 'OSM-Betriebe als Anker, übrige Arbeitsplätze auf der Nichtwohnfläche (Betriebssynthese nach Le et al. 2016)',
                  ('A' if amtlich else 'L') + '/S', f"{bp['betriebe']} Betriebe ({bp['aus_osm']} aus OSM), {bp['arbeitsplaetze']} Arbeitsplätze; "
                  + ('Summe je Gemeinde amtlich (Beschäftigte am Arbeitsort)' + (f", geschätzt für {', '.join(geschaetzt)}" if geschaetzt else '')
                     if amtlich else 'Arbeitsplätze geschätzt (keine offenen Daten am Arbeitsort)')
                  + f"; Branchenmix weicht {100 * bp['branchen_abweichung']:.1f} % vom Landesmix ab"))
        if geschaetzt and not amtlich:
            z.append(('Bekannte Schwäche', 'Arbeitsplätze DE', '–', 'Beschäftigte am Arbeitsort sind für Deutschland nicht offen abrufbar '
                      '(Bundesagentur für Arbeit blockt automatische Abrufe); geschätzt aus den Erwerbstätigen am Wohnort. Einpendler '
                      'von außerhalb und damit die Zentralität der Kernstadt sind unterschätzt'))
    ap = D('arbeit_pruefung.json')
    if ap:
        z.append(('Erwerbsstatus und Jobvergabe', 'Erwerbsquoten nach Alter × Geschlecht, auf die amtliche Zahl je Gemeinde skaliert; '
                  'doppelt beschränktes Gravitationsmodell der Pendler (Furness)', 'B/L',
                  f"{ap['erwerbstaetige']} Erwerbstätige (Abweichung {100 * ap['erwerbstaetige_abweichung']:.1f} %), Arbeitsweg Median "
                  f"{ap['arbeitsweg_km_median']} km, {ap['einpendler_von_aussen']} Arbeitsplätze durch Einpendler von außerhalb"
                  + (f"; Auspendleranteil je Gemeinde ±{ap['auspendler_abweichung_pp']} Prozentpunkte zum amtlichen Wert" if 'auspendler_abweichung_pp' in ap else '')))
    vm = D('verkehrsmittel_pruefung.json')
    if vm:
        sp = ', '.join(f"{m} {100 * v:.0f} %" for m, v in vm['modal_split'].items())
        z.append(('Verkehrsmittelwahl', 'verschachteltes Logit (Fahrzeug je Tour, Gehen/Öffis/Mitfahren je Weg) auf R5-Reisezeiten', 'S/L',
                  f"Modal Split (Wege der Einwohner) {sp}; Pkw je 1 000 Einwohner {vm['pkw_je_1000']} (Annahme); "
                  'Konstanten geschätzt, noch nicht an einem amtlichen Modal Split der Stadt geprüft'))
    vs = D('verkehr_pruefung.json')
    if vs:
        sim = vs['simulation']
        z.append(('Verkehrssimulation (Kfz)', 'Warteschlangenmodell im Rust-Kern auf dem OSM-Netz, Routen im Gleichgewicht (MSA); '
                  'Nachfrage aus den Tagesplänen, Regionalverkehr des Umlands, Wirtschaftsverkehr (Touren der Betriebe), '
                  'Durchgangsverkehr aus Kordonzählstellen', 'L',
                  (f"Prüfung ohne Anpassung an {vs['pruefstellen']} Zählstellen (Pkw, Median der Querschnitte entlang des Zählabschnitts): "
                   f"R² {vs['r2']}, Korrelation {vs['korrelation']}, mittlere Abweichung "
                   f"{100 * vs['mittlere_abweichung']:.0f} %, Summe simuliert/gezählt {vs['summe_simuliert_zu_gezaehlt']}" if vs['pruefstellen'] else 'keine Zählstellen zur Prüfung')
                  + f"; {sim['angekommen']} Fahrten, {sim['fahrzeug_km']:.0f} Fz-km, mittlere Geschwindigkeit {sim['v_mittel_kmh']} km/h"))
        if vs['pruefstellen'] and (vs['summe_simuliert_zu_gezaehlt'] or 1) < 0.9:
            z.append(('Bekannte Schwäche', 'Verkehrsmenge', '–', 'die simulierte Menge liegt unter den Zählungen, am stärksten auf den '
                      'Hauptachsen; Raten des Wirtschafts- und Touristenverkehrs sind angenommen'))
        grenz = D('boundaries.geojson')
        fremd = [f['properties'].get('name') for f in (grenz or {}).get('features', []) if f['properties'].get('kind') == 'gemeinde'
                 and {5: 'AT', 8: 'DE'}.get(len(f['properties'].get('gkz') or '')) not in (None, P.cfg.get('land'))]
        if fremd:
            z.append(('Bekannte Schwäche', 'Staatsgrenze im Gebiet', '–', f"{', '.join(fremd)} liegt jenseits der Staatsgrenze im Gebiet; "
                      'die Zielwahl der Bewohner kennt die Grenze nicht, der Verkehr über die Grenzbrücken ist deshalb eher zu hoch '
                      '(für Pendler und Umland ist der Grenzeffekt berücksichtigt)'))
    wv = D('wirtschaftsverkehr_pruefung.json')
    if wv:
        z.append(('Wirtschaftsverkehr (Pkw, Lieferwagen)', 'Tourenmodell nach WIVER, Fahrten je Arbeitsplatz nach Branche (Größenordnung KiD 2010)', 'S/L',
                  f"{wv['touren']} Touren, {wv['fahrten']} Fahrten ({wv['fahrten_je_arbeitsplatz']} je Arbeitsplatz); Raten je Branche angenommen, "
                  'nicht an einer Erhebung der Stadt geprüft'))
    lv = D('lieferverkehr_pruefung.json'); vsl = (D('verkehr_pruefung.json') or {}).get('lkw'); bu = D('busse_pruefung.json')
    if lv:
        z.append(('Lkw-Lieferverkehr', 'Güterströme der Betriebe (Schritt wirtschaft) × Tonnen je Euro (Straßengüterverkehrsstatistik, '
                  'Input-Output-Tabelle); Zuladung und Leerfahrten angenommen', 'B/L',
                  f"{lv['tonnen_gebiet_jahr'] / 1e6:.1f} Mio. t im Jahr, {lv['fahrten']} Lkw-Fahrten je Werktag"
                  + (f"; Prüfung ohne Anpassung an {vsl['pruefstellen']} Zählstellen (Lkw): Korrelation {vsl['korrelation']}, "
                     f"Summe simuliert/gezählt {vsl['summe_simuliert_zu_gezaehlt']}" if vsl and vsl.get('pruefstellen') else '')))
        if vsl and vsl.get('summe_simuliert_zu_gezaehlt') and vsl['summe_simuliert_zu_gezaehlt'] < 0.7:
            z.append(('Bekannte Schwäche', 'Lkw-Menge', '–', ('Reisebusse fehlen; ' if bu and bu.get('feeds') else 'Busse fehlen (kein Fahrplan); ')
                      + 'ausländische Lkw fehlen in der Tonnenstatistik, Baustellen- und Entsorgungsverkehr sind über den Güterwert schlecht abgebildet'))
    bu = D('busse_pruefung.json')
    if bu and bu.get('feeds'):
        z.append(('Linienbusse', 'Fahrplan (GTFS) ' + ', '.join(bu['feeds']) + f", Stichtag {bu['stichtag']}; Abschnitte zwischen Haltestellen im Netz", 'A',
                  f"{bu['fahrten_bus']} Busfahrten im Gebiet, {bu['abschnitte']} Abschnitte; zählen wie die Zählstellen zu den Fahrzeugen über 3,5 t"))
    wi = D('wirtschaft.json')
    if wi:
        pr = wi['pruefung']; ab = pr.get('abteilungen', {})
        teil = ', '.join(f"{c} {v['verhaeltnis']:.2f}" for c, v in ab.items() if c in ('47', '56', '55', '45'))
        z.append(('Wirtschaft: Umsätze und Bilanzen', 'Konsum der Haushalte und Gäste über die Besuche der Tagespläne (VGR-Konsum je Kopf), '
                  'Bilanz je Betrieb nach Input-Output-Tabelle 2021 und VGR ' + str(wi['jahr']) + ', Lieferketten nach FLQ',
                  'C' if pr.get('uebertragen') else 'B/L',
                  ('Kennzahlen aus Österreich übertragen; ' if pr.get('uebertragen') else '')
                  + f"Prüfung gegen die Gesamtrechnung (Produktionswert simuliert / Arbeitsplätze × Produktionswert je Arbeitsplatz) für die "
                  f"vom Konsum bestimmten Abteilungen: {teil}; übrige Branchen per Konstruktion 1. {pr['betriebe_mit_verlust']} von {pr['betriebe']} "
                  'Betrieben mit Verlust'))
        if not pr.get('uebertragen'):
            ks = sum(g['kommunalsteuer_simuliert'] for g in wi['gemeinden'].values() if 'amtlich' in g)
            ab_ = sum(g['amtlich']['gemeindeabgaben'] for g in wi['gemeinden'].values() if 'amtlich' in g)
            if ab_:
                z.append(('Gemeindefinanzen', 'Statistik Austria, Gemeindefinanzen (amtlich, 2019); Kommunalsteuer (3 % der Bruttolohnsumme) simuliert', 'A/L',
                          f"simulierte Kommunalsteuer {ks / 1e6:.0f} Mio. € gegen amtliche Gemeindeabgaben insgesamt {ab_ / 1e6:.0f} Mio. € (2019, "
                          'einschließlich Grundsteuer und sonstiger Abgaben; die Kommunalsteuer allein ist offen nicht ausgewiesen)'))
    wm = D('wohnungsmarkt.json')
    if wm:
        rv = wm['rechtsverhaeltnis_prozent']; at = 'mikrozensus_bundesland_prozent' in wm
        eig = rv.get('hauseigentum', 0) + rv.get('wohnungseigentum', 0)
        teil = f"Eigentum {eig:.0f} %, private Miete {rv.get('miete', 0):.0f} %" + (
            f", Gemeinde {rv.get('gemeinde', 0):.0f} %, Genossenschaft {rv.get('genossenschaft', 0):.0f} %, sonstige {rv.get('sonstige', 0):.0f} %" if at else '')
        if at:
            mz = wm['mikrozensus_bundesland_prozent']
            vgl = (f"; Bundesland laut Mikrozensus Eigentum {mz['hauseigentum'] + mz['wohnungseigentum']:.0f} %, Miete {mz['andere_hauptmiete']:.0f} %, "
                   f"Gemeinde {mz['gemeinde']:.0f} %, Genossenschaft {mz['genossenschaft']:.0f} % (das Gebiet ist städtischer)")
        z.append(('Wohnungsmarkt: Wohnungen und Rechtsverhältnis',
                  'Mikrozensus Wohnen 2025 (Rechtsverhältnis nach Gebäudegröße, Bundesland, Gemeindegröße und Haushaltsgröße; Gemeinde- und '
                  'Genossenschaftshäuser nach Bauperiode)' if at else 'Zensus 2022: Eigentümerquote und Baujahr der Wohnungen im 100-m-Gitter',
                  'B/S' if at else 'A/S',
                  f"{wm['wohnungen']} Wohnungen, {wm['leerstand_prozent']} % ohne Haushalt im Modell; {teil}" + (vgl if at else
                  f"; Leerstandsquote laut Zensus (Median der Zellen) {wm.get('zensus_leerstand_prozent', '–')} %")))
        mm = wm['miete_m2_mittel']
        if at:
            z.append(('Wohnungsmarkt: Mieten und Kaufpreise', 'Mieten: Mikrozensus 2025 je Bundesland nach Rechtsverhältnis, Bauperiode, '
                      'Gemeindegröße und Mietvertragsdauer; Kaufpreise: Immobilien-Durchschnittspreise 2025 je Bezirk, Bauperiode und Wohnfläche '
                      '(Statistik Austria); Lagefaktor hedonisch (Arbeitsplätze in 30 min, Versorgung, Freiraum, Straßenlärm)', 'A/B/L',
                      f"Nettomiete je m²: privat {mm.get('miete', 0):.2f} €, Gemeinde {mm.get('gemeinde', 0):.2f} €, Genossenschaft "
                      f"{mm.get('genossenschaft', 0):.2f} €; Neuvertrag (Median) {wm['marktmiete_m2_median']:.2f} €; Kaufpreis (Median) "
                      f"{wm['preis_m2_median']:,.0f} € je m²".replace(',', ' ')))
            bw = wm.get('bodenwert_gegen_baugrund')
            if bw:
                z.append(('Wohnungsmarkt: Bodenwert', 'Verkehrswert der Wohnungen minus Gebäudewert je m² Grund, über die Nachbarschaft '
                          'ausgebreitet', 'L/S', f"Prüfung ohne Anpassung gegen die Baugrundpreise je Gemeinde (Statistik Austria, "
                          f"{len(bw['gemeinden'])} Gemeinden, Häuser mit 1–2 Wohnungen): Rangkorrelation {bw['rangkorrelation']}, "
                          f"Median simuliert/amtlich {bw['median_verhaeltnis']}, mittlere Abweichung {bw['mittlere_abweichung_prozent']} %"))
            if wm.get('uebertragen_wohnungen'):
                z.append(('Bekannte Schwäche', 'Wohnungsmarkt jenseits der Grenze', '–', f"{wm['uebertragen_wohnungen']} Wohnungen in Gemeinden "
                          'jenseits der Staatsgrenze: österreichische Mieten und Preise des Nachbarbezirks übertragen'))
            z.append(('Bekannte Schwäche', 'Bauperiode', '–', 'kein offenes Baujahr je Gebäude in Österreich: Verteilung je Gemeinde aus dem '
                      'Mikrozensus, welches Gebäude alt ist, nur geschätzt (Abstand zu alten Gebäuden laut OSM)'))
        else:
            mz_ = wm.get('miete_gegen_zensus', {})
            z.append(('Wohnungsmarkt: Mieten und Kaufpreise', 'Mieten: Niveau je Gemeinde aus der Zensus-Nettokaltmiete (Gitter), Lagefaktor '
                      'hedonisch; Kaufpreise: Jahresmiete × Vervielfältiger (Literatur, keine offenen Kaufpreise)', 'A/C',
                      f"Nettokaltmiete privat {mm.get('miete', 0):.2f} € je m²; Prüfung je 100-m-Zelle gegen den Zensus: Korrelation "
                      f"{mz_.get('korrelation', '–')}, mittlere Abweichung {mz_.get('mittlere_abweichung_prozent', '–')} % ({mz_.get('zellen', 0)} Zellen)"))
        z.append(('Bekannte Schwäche', 'Straßenlärm', '–', f"{wm['lage']['laerm_ueber_55db_prozent']} % der Wohnungen über 55 dB (Lden) nach einer "
                  'einfachen Ausbreitungsformel auf allen simulierten Straßen; amtliche Lärmkarten erfassen nur Hauptstraßen, Prüfung folgt in Phase G'))
    uz = D('umzuege_pruefung.json')
    if uz:
        sj = uz['simuliert_je_1000']
        txt = (f"{len(uz['jahre'])} Jahre; je 1 000 Einwohner und Jahr: innerhalb der Gemeinden {sj['innerhalb_gemeinde']}, zwischen den Gemeinden "
               f"des Gebiets {sj['zwischen_gemeinden_im_gebiet']}, Wegzug {sj['weg_aus_dem_gebiet']} (angenommener Anteil)"
               + (f"; Umzugsweite Median {uz['umzugsweite_km']['median']} km" if 'umzugsweite_km' in uz else ''))
        if 'amtlich' in uz:
            aj = uz['amtlich']['je_1000']
            txt += (f"; Prüfung ohne Anpassung gegen die Binnenwanderung ({uz['amtlich']['quelle'].split('Österreichs ')[-1]}): innerhalb "
                    f"{aj['innerhalb_gemeinde']} (Verhältnis {uz['verhaeltnis_je_1000']['innerhalb_gemeinde']}), zwischen den Gemeinden "
                    f"{aj['zwischen_gemeinden_im_gebiet']} (Verhältnis {uz['verhaeltnis_je_1000']['zwischen_gemeinden_im_gebiet']})")
        z.append(('Wohnungsmarkt: Umzüge', 'Rechenkern (stadtsim-wohnen): Umzugswunsch aus der Mietvertragsdauer (Mikrozensus 2025) bzw. '
                  'Literatur (Eigentümer), Wohnungswahl per Logit (Fläche, Kosten zum Einkommen, Lage, Arbeitsweg), Marktmiete nach Leerstand',
                  'B/L/S' if 'amtlich' in uz else 'C/L/S', txt))
        if 'amtlich' in uz and uz['verhaeltnis_je_1000']['zwischen_gemeinden_im_gebiet'] > 1.5:
            z.append(('Bekannte Schwäche', 'Umzüge zwischen Gemeinden', '–', 'zu viele Umzüge zwischen den Gemeinden des Gebiets: die Bindung an '
                      'die Gemeinde (Familie, Schule, Vereine) ist in der Wohnungswahl nur grob abgebildet; die Logit-Gewichte sind nicht geschätzt'))
    sb = D('stichproben_bevoelkerung.json')
    if sb:
        w = sb.get('wohnungen_je_gebaeude')
        if w:
            z.append(('Stichprobe: Wohnungen je Gebäude', 'OpenStreetMap building:flats (nicht im Modell verwendet)', '–',
                      f"{w['gebaeude']} Gebäude: Rangkorrelation {w['rangkorrelation']}, Median Modell/OSM {w['median_modell_zu_osm']}, "
                      f"{round(100 * w['innerhalb_30_prozent'])} % innerhalb ±30 %; " + ', '.join(
                          f"{k['klasse']} Wohnungen: Modell {k['modell_mittel']} gegen {k['osm_mittel']}" for k in w['klassen'])))
            if w['rangkorrelation'] < 0.6:
                z.append(('Bekannte Schwäche', 'Wohnungen je Gebäude', '–', 'innerhalb einer Rasterzelle werden Wohnungen und Einwohner nach '
                          'Fläche verteilt: mittlere Häuser bekommen zu viele, große Wohnanlagen zu wenige Wohnungen'))
        zz = sb.get('zensus_zellen')
        if zz:
            t = zz['typen']
            z.append(('Stichprobe: Haushalte je 100-m-Zelle', zz['quelle'], '–',
                      f"Korrelation je Zelle ({zz['zellen']} Zellen): Paare mit Kindern {t.get('paar_kinder', {}).get('korrelation')}, "
                      f"Alleinlebende {t.get('allein', {}).get('korrelation')}, Alleinerziehende {t.get('alleinerziehend', {}).get('korrelation')}; "
                      f"Anteil unter 18 Jahren (unabhängig) {zz['unter_18']['korrelation']}. {zz['hinweis']}"))
        stt = sb.get('stadtteile')
        if stt and stt['zeilen'] and P.cfg.get('land') == 'AT':
            u = [r['unter_15_prozent'] for r in stt['zeilen'] if r['personen'] > 2000]
            if u and max(u) - min(u) < 3:
                z.append(('Bekannte Schwäche', 'Familien je Stadtteil', '–', f"der Anteil unter 15 Jahren liegt in allen Stadtteilen zwischen "
                          f"{min(u)} und {max(u)} %; die Stadtstatistik zeigt deutliche Unterschiede (Zentrum niedrig, große Wohnanlagen hoch). "
                          'In Österreich gibt es kein offenes kleinräumiges Alter; die Lage der Haushaltstypen ist aus Freiburg übertragen'))
    if wi and wi.get('stichproben'):
        t = '; '.join(f"{x['name']}: " + ', '.join(f"{k} {v}" for k, v in x['verhaeltnis'].items()) for x in wi['stichproben'] if x['verhaeltnis'])
        z.append(('Stichprobe: Einrichtungen (Wirtschaft)', 'öffentliche Zahlen einzelner Einrichtungen (stichproben.toml, nicht im Modell)', '–',
                  'Modell/real: ' + t))
    if wi and wi.get('regional_lse', {}).get('abschnitte'):
        t = ', '.join(f"{k} {v['modell_umsatz_je_arbeitsplatz'] / max(v['lse_umsatz_je_beschaeftigtem'], 1):.2f}" for k, v in wi['regional_lse']['abschnitte'].items())
        z.append(('Stichprobe: Region laut LSE', f"Leistungs- und Strukturstatistik 2024, NUTS 3 {wi['regional_lse']['nuts3']}", '–',
                  'Umsatz je Arbeitsplatz Modell/LSE je Abschnitt: ' + t + ' (C: österreichisches Mittel der Industrie, in der Region kleinere Betriebe)'))
    tp = D('touristen_pruefung.json')
    if tp and 'fahrten' in tp:
        z.append(('Touristenverkehr (Pkw)', f"Gäste und Ankünfte: {tp['quelle']}; Verhalten (Pkw-Anteil, Ausflüge, Tagesgäste) angenommen", 'A/S',
                  f"{tp['gaeste_je_nacht']} Gäste je Nacht, {tp['ankuenfte_je_tag']} Ankünfte je Tag, {tp['fahrten']} Pkw-Fahrten "
                  f"(Anreise {tp.get('anreise_pkw', 0)}, Ausflüge {tp.get('ausfluege_pkw', 0)}, Tagesgäste {tp.get('tagesgaeste_pkw', 0)})"))
    n = D('netz.json')
    if n:
        m = n['meta']
        z.append(('Verkehrsmodell (Kfz)', 'Gravitationsmodell auf dem OSM-Netz', 'A' if m.get('r2') is not None else 'C',
                  f"kalibriert an {m['n']} Zählwerten, R² {m['r2']}, mittlere Abweichung {m['mape']} %" if m.get('r2') is not None
                  else f"nicht kalibriert: keine Zählstellen; Faktoren aus {P.cfg.get('referenzstadt', {}).get('name', 'der Referenzstadt')} übertragen (nur Größenordnung)"))
    e = D('erreichbarkeit.json')
    if e:
        mod = ', '.join(e['werte'])
        fl = D('flaechen.json') or []
        nk = sum(1 for x in fl if x['cat'] == 'konsum')
        if ln and ln['stufe'].startswith('C'):
            z.append(('Bekannte Schwäche', 'OSM-Rückfall', '–', f"{nk} Konsuminseln: Ortszentren und Fachmärkte (in OSM oft als Gewerbe erfasst) "
                      'fehlen häufig, die Wege zum nächsten Konsum sind deshalb eher zu lang'))
        z.append(('Erreichbarkeit', 'R5 auf OSM-Netz' + (' + Fahrplan ' + ', '.join(e['gtfs']) if e['gtfs'] else ''), 'A' if e['gtfs'] else 'C',
                  f"{len(e['zellen'])} Wohnlagen; Verkehrsmittel {mod}" + ('' if e['gtfs'] else '; ohne Öffis (kein Fahrplan)')))
    st = D('oev_stichprobe.json')
    if st:
        z.append(('Prüfung Öffi-Reisezeiten', 'eigene Auswertung von stop_times.txt gegen R5', '–',
                  f"{st['ok']} von {st['n']} innerhalb ±{st['toleranz_min']} min"))
    return z


def guete(stadt):
    P = lade(stadt)
    z = zeilen(P)
    md = [f"# Gütetabelle {P['name']}", '',
          'Automatisch erzeugt (`python -m stadtsim guete`). Stufe: A = lokal/amtlich, B = national, C = global (Rückfall).', '',
          '| Ebene | Quelle | Stufe | Güte |', '|---|---|---|---|']
    md += [f'| {a} | {b} | {c} | {d} |' for a, b, c, d in z]
    open(P.pfad('GUETE.md'), 'w', encoding='utf8').write('\n'.join(md) + '\n')
    json.dump([dict(zip(('ebene', 'quelle', 'stufe', 'guete'), r)) for r in z], open(P.daten('guete.json'), 'w', encoding='utf8'),
              ensure_ascii=False, indent=1)
    print('\n'.join(md))
