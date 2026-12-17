"""Export der Verkehrssimulation für die App: verkehr.bin.gz (gzip, Binärformat mit JSON-Kopf).

Aufbau (little endian): b'SSV1', u32 Länge des Kopfes, Kopf (JSON, UTF-8), Auffüllung auf 4 Byte, dann die Abschnitte in
der Reihenfolge von kopf['abschnitte'] ([name, typ, anzahl]); typ ist ein numpy-Typ (f4, u4, i4, u2, u1).

Strecken (n, gerichtet):  geo_off u4[n+1], geo f4[2·Punkte] (lon, lat), klasse u1[n], gegen i4[n], frei f4[n] (s),
                           name u4[n] (Index in kopf['namen']), b u2[n·24] (Einfahrten je Stunde), l u2[n·24] (davon Lkw), t u2[n·24] (Fahrzeit je
                           Stunde in Zehntelsekunden; 0 = keine Fahrt in der Stunde)
Fahrten (Stichprobe, m):   f_art u1[m] (Index in kopf['arten']), f_ab u4[m] (Abfahrt, s ab Mitternacht), f_off u4[m+1],
                           f_str u2 oder u4 (Strecken der Route)
Kopf: n, m, anteil (Stichprobe), klassen, namen, arten, zaehlstellen (gezählt gegen simuliert, je Stunde), kennzahlen.
"""
import gzip, json
import numpy as np, pandas as pd, pyarrow.parquet as pq

pq_spalten = lambda p: pq.read_schema(p).names

ARTEN = ['binnen', 'ein', 'aus', 'umland', 'wirtschaft', 'tourist', 'durch', 'lkw', 'bus']


def export(P, ziel, max_fahrten=35000, anteil=0.1):
    L = pd.read_parquet(P.daten('strassen_links.parquet'))
    S = pd.read_parquet(P.daten('verkehr_sim.parquet'))
    vp = P.json('daten', 'verkehr_pruefung.json')
    n = len(L)
    klassen = sorted(L['klasse'].unique().tolist())
    namen_s = (L['name'].fillna('').astype(str) + '|' + L['ref'].fillna('').astype(str))
    namen, name_idx = np.unique(namen_s.to_numpy(), return_inverse=True)
    lens = L['lon'].str.len().to_numpy()
    geo_off = np.r_[0, np.cumsum(lens)].astype('u4')
    geo = np.column_stack([np.concatenate(L['lon'].to_numpy()), np.concatenate(L['lat'].to_numpy())]).astype('f4').ravel()
    frei = (L['laenge_m'] / (L['v_kmh'].clip(lower=5) / 3.6)).clip(lower=1).to_numpy('f4')
    b = S[[f'b{h}' for h in range(24)]].to_numpy().clip(0, 65535).astype('u2')
    l = (S[[f'l{h}' for h in range(24)]].to_numpy() if 'l0' in S else np.zeros_like(b)).clip(0, 65535).astype('u2')   # davon Lkw
    t = (S[[f't{h}' for h in range(24)]].to_numpy() * 10).clip(0, 65535).round().astype('u2')
    abschnitte = [('geo_off', geo_off), ('geo', geo), ('klasse', L['klasse'].map({k: i for i, k in enumerate(klassen)}).to_numpy('u1')),
                  ('gegen', L['gegenrichtung'].to_numpy('i4')), ('frei', frei), ('name', name_idx.astype('u4')), ('b', b.ravel()), ('l', l.ravel()), ('t', t.ravel())]
    # Stichprobe der Fahrten (gleichmäßig über alle Arten): jede k-te Fahrt
    m = 0
    if P.daten('kfz_routen.parquet').exists():
        R = pd.read_parquet(P.daten('kfz_routen.parquet'))
        if 'lkw' in R: R.loc[(R['lkw'] == 1) & (R['art'] != 'bus'), 'art'] = 'lkw'   # Lkw (auch Durchgang) als eigene Art, Busse bleiben Busse
        R = R[['art', 'abfahrt_s', 'strecken']]
        R = R[R['strecken'].str.len() > 0].assign(abfahrt_s=lambda r: r['abfahrt_s'].clip(lower=0))   # wie im Kern: frühestens 0 Uhr
        k = max(1, int(np.ceil(1 / anteil)), int(np.ceil(len(R) / max_fahrten)))
        R = R.sample(frac=1, random_state=P.cfg['synthese']['seed']).iloc[::k].sort_values('abfahrt_s')
        anteil = 1 / k; m = len(R)
        f_str = np.concatenate(R['strecken'].to_numpy()).astype('u2' if n < 65536 else 'u4')
        abschnitte += [('f_art', R['art'].map({a: i for i, a in enumerate(ARTEN)}).fillna(0).to_numpy('u1')),   # Art (Lkw als eigene Art)
                       ('f_ab', R['abfahrt_s'].to_numpy('u4')), ('f_off', np.r_[0, np.cumsum(R['strecken'].str.len().to_numpy())].astype('u4')),
                       ('f_str', f_str)]
    fahrten_je_art = {}
    if P.daten('kfz_routen.parquet').exists():
        ra = pd.read_parquet(P.daten('kfz_routen.parquet'), columns=[c for c in ('art', 'lkw') if c in pq_spalten(P.daten('kfz_routen.parquet'))])
        if 'lkw' in ra: ra.loc[(ra['lkw'] == 1) & (ra['art'] != 'bus'), 'art'] = 'lkw'
        fahrten_je_art = {a: int(c) for a, c in ra['art'].value_counts().items()}
    # Zählstellen: gezählt (Pkw, Werktag, je Stunde aus dem Tagesgang) gegen simuliert (Querschnitt mit dem Median des Abschnitts)
    zs = {str(z['id']): z for z in (P.json('daten', 'traffic.json') if P.daten('traffic.json').exists() else [])}
    pkw = b.astype(np.int64) - l
    dtv = pkw.sum(1)
    stellen = []
    for v in vp.get('vergleich', []):
        z = zs.get(str(v['id']), {})
        gang = np.zeros(24)
        for d in z.get('dirs', []):
            if d.get('werktag'): gang += np.array(d['werktag'][:24], float)
        pkw_faktor = (z['jdtv'] - z.get('lkw', 0)) / z['jdtv'] if z.get('jdtv') else 1
        quer = v.get('median_strecken') or v['strecken']   # Querschnitt, der den verglichenen Tageswert trägt
        stellen.append({'id': v['id'], 'name': v['name'], 'road': v['road'], 'pos': z.get('pos'), 'kordon': v['kordon'],
                        'gezaehlt': v['gezaehlt_pkw'], 'simuliert': v['simuliert'], 'strecken': quer,
                        'gezaehlt_h': [round(x * pkw_faktor) for x in gang] if gang.sum() else None,
                        'simuliert_h': [int(x) for x in pkw[quer].sum(0)], 'simuliert_quer': int(dtv[quer].sum()),
                        'gezaehlt_lkw': v.get('gezaehlt_lkw'), 'simuliert_lkw': v.get('simuliert_lkw')})
    kopf = {'n': n, 'm': m, 'anteil': anteil, 'klassen': klassen, 'namen': namen.tolist(), 'arten': ARTEN,
            'abschnitte': [[nm, a.dtype.str[1:], int(a.size)] for nm, a in abschnitte],
            'zaehlstellen': stellen,
            'pruefung': {k: vp.get(k) for k in ('pruefstellen', 'r2', 'korrelation', 'mittlere_abweichung', 'summe_simuliert_zu_gezaehlt', 'hinweis', 'lkw')},
            'simulation': {k: vp['simulation'].get(k) for k in ('angekommen', 'fahrzeug_km', 'fahrzeug_h', 'v_mittel_kmh')},
            'fahrten_je_art': fahrten_je_art}
    kb = json.dumps(kopf, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    teile = [b'SSV1', np.uint32(len(kb)).tobytes(), kb, b'\0' * ((-len(kb)) % 4)]
    for _, a in abschnitte:
        roh = np.ascontiguousarray(a).astype(a.dtype.newbyteorder('<')).tobytes()
        teile += [roh, b'\0' * ((-len(roh)) % 4)]
    with open(ziel, 'wb') as f:
        f.write(gzip.compress(b''.join(teile), 6, mtime=0))   # ohne Zeitstempel: gleicher Inhalt, gleiche Datei
    return {'strecken': n, 'fahrten': m, 'anteil': anteil}
