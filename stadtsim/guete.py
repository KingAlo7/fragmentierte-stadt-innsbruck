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
