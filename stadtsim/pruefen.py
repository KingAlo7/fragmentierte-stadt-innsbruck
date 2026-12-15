"""Prüfwerte einer Stadt: Kennzahlen aus den berechneten Daten, verglichen mit pruefwerte.json.

Sie dienen als Regressionstest: Ein Umbau des Codes darf sie bei gleichen Rohdaten nicht verändern.
Ändern sich die Rohdaten (neuer OSM-Auszug), werden die Werte bewusst neu gespeichert (--speichern),
und das Manifest nennt den Datenstand, zu dem sie gehören.
"""
import base64, json, math
from collections import Counter, defaultdict
import numpy as np


def werte(P):
    D = lambda n: P.json('daten', n)
    w = {}
    net = D('netz.json')
    w['verkehr'] = {'r2': net['meta']['r2'], 'mape': net['meta']['mape'], 'zaehlwerte': net['meta']['n'],
                    'faktoren': net['meta']['faktoren'], 'abschnitte': len(net['edges']),
                    'kfz_summe': sum(sum(x) for e in net['edges'] for x in (e['f'] or [], e['b'] or []))}
    heat = D('heat.json')
    w['heatmap'] = {'raster': [heat['w'], heat['h']], 'sigma_m': heat['sigma_m'], 'zellen_ueber_30': {}, 'mittel': {}}
    for k, b in heat['cats'].items():
        v = np.frombuffer(base64.b64decode(b), np.uint8)
        w['heatmap']['zellen_ueber_30'][k] = int((v > 0.3 * 255).sum())
        w['heatmap']['mittel'][k] = round(float(v.mean()), 4)
    bl = D('bloecke.geojson')['features']
    w['bloecke'] = dict(Counter(f"{f['properties']['ebene']}:{f['properties']['cat']}" for f in bl))
    for name in ('flaechen.json', 'flaechen_wohnen.json'):
        fl = D(name); ha = defaultdict(float)
        for f in fl: ha[f['cat']] += f['ha']
        w[name.split('.')[0]] = {'anzahl': dict(Counter(f['cat'] for f in fl)), 'ha': {k: round(v, 1) for k, v in ha.items()},
                                 'mit_handtext': sum(f['hand'] for f in fl), 'namen': sorted(f['name'] for f in fl)}
    w['orte'] = len(D('orte.json'))
    if P.daten('erreichbarkeit.json').exists():
        er = D('erreichbarkeit.json'); mx = er['max_min']
        w['erreichbarkeit'] = {'wohnorte': len(er['zellen']), 'gtfs': er['gtfs'], 'median_min': {
            f'{m} {z}': {k: float(np.median([x if x is not None else mx for x in v])) for k, v in kk.items()}
            for m, zz in er['werte'].items() for z, kk in zz.items()}}
    if P.daten('oev_stichprobe.json').exists():
        s = D('oev_stichprobe.json'); w['oev_stichprobe'] = {'ok': s['ok'], 'n': s['n'], 'toleranz_min': s['toleranz_min']}
    w['zaehlstellen'] = len(D('traffic.json'))
    man = P.pfad('manifest.json')
    if man.exists():
        m = json.load(open(man, encoding='utf8'))['schritte']
        w['rohdaten'] = {k: v for s in m.values() for k, v in s.get('ausgaben', {}).items() if k.startswith('roh/')}
    return w


def _vergleich(a, b, pfad, out, rel=1e-9):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a: out.append(f'{pfad}.{k}: neu ({b[k]!r:.80})')
            elif k not in b: out.append(f'{pfad}.{k}: fehlt (war {a[k]!r:.80})')
            else: _vergleich(a[k], b[k], f'{pfad}.{k}', out, rel)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if not math.isclose(a, b, rel_tol=rel, abs_tol=1e-12): out.append(f'{pfad}: {a} → {b}')
    elif isinstance(a, list) and isinstance(b, list) and all(isinstance(x, str) for x in a + b):
        weg, neu = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        if weg or neu or len(a) != len(b): out.append(f'{pfad}: {len(weg)} weg {weg[:3]}, {len(neu)} neu {neu[:3]}')
    elif a != b:
        out.append(f'{pfad}: {a!r:.80} → {b!r:.80}')


def pruefen(P, speichern=False):
    w = werte(P)
    ref = P.pfad('pruefwerte.json')
    if speichern or not ref.exists():
        json.dump(w, open(ref, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
        print('gespeichert:', ref)
        return True
    alt = json.load(open(ref, encoding='utf8'))
    abw = []
    _vergleich(alt, w, P.id, abw)
    v = w['verkehr']
    print(f"Verkehr: R² {v['r2']}, mittlere Abweichung {v['mape']} % an {v['zaehlwerte']} Zählwerten; "
          f"Inseln: {sum(w['flaechen']['anzahl'].values())}, Wohn-Teilflächen: {sum(w['flaechen_wohnen']['anzahl'].values())}")
    if abw:
        print(f'{len(abw)} Abweichungen von {ref.name}:')
        for x in abw[:40]: print('  ', x)
        return False
    print('Prüfwerte unverändert.')
    return True
