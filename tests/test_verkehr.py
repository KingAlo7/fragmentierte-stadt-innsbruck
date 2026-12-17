"""Phase D3: Straßennetz, Kfz-Nachfrage und Verkehrssimulation."""
import json
from pathlib import Path
import numpy as np, pandas as pd
import pytest

STAEDTE = Path(__file__).resolve().parent.parent / 'staedte'


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_netz_und_nachfrage(stadt):
    d = STAEDTE / stadt / 'daten'
    if not (d / 'verkehr_pruefung.json').exists(): pytest.skip('Verkehrssimulation nicht gebaut')
    K = pd.read_parquet(d / 'strassen_knoten.parquet'); L = pd.read_parquet(d / 'strassen_links.parquet')
    assert L['von'].between(0, len(K) - 1).all() and L['nach'].between(0, len(K) - 1).all()
    assert (L['laenge_m'] > 0).all() and (L['kap_h'] > 0).all() and (L['v_kmh'] > 0).all()
    # Ein- und Ausfahrten nur am Rand und nicht an Wohnstraßen
    assert not (K['einfahrt'] & ~K['rand']).any()
    neben = L['klasse'].isin(['residential', 'living_street', 'unclassified'])
    haupt = set(L.loc[~neben, 'von']) | set(L.loc[~neben, 'nach'])
    if haupt & set(K.loc[K['rand'], 'id']):
        assert K.loc[K['einfahrt'], 'id'].isin(haupt).all()
    F = pd.read_parquet(d / 'kfz_fahrten.parquet')
    assert (F['von'] != F['nach']).all()
    assert F['abfahrt_s'].between(0, 30 * 3600).all()
    # Außenverkehr beginnt bzw. endet an Randknoten, Binnenverkehr nicht
    rand = K.set_index('id')['rand']
    assert rand.reindex(F.loc[F['art'] == 'ein', 'von']).all() and rand.reindex(F.loc[F['art'] == 'aus', 'nach']).all()
    assert not rand.reindex(F.loc[F['art'] == 'binnen', 'von']).any()


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_simulation(stadt):
    d = STAEDTE / stadt / 'daten'
    if not (d / 'verkehr_pruefung.json').exists(): pytest.skip('Verkehrssimulation nicht gebaut')
    vp = json.load(open(d / 'verkehr_pruefung.json', encoding='utf8'))
    sim = vp['simulation']
    assert sim['nicht_angekommen'] <= 0.001 * sim['angekommen']
    assert sim['v_mittel_kmh'] > 15, 'Netz im Dauerstau'
    S = pd.read_parquet(d / 'verkehr_sim.parquet')
    L = pd.read_parquet(d / 'strassen_links.parquet')
    assert len(S) == len(L)
    b = S[[f'b{h}' for h in range(24)]].to_numpy()
    assert (b >= 0).all() and b.sum() > 0
    if vp['pruefstellen']:
        assert vp['korrelation'] > 0.4
        assert 0.5 < vp['summe_simuliert_zu_gezaehlt'] < 1.3


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_export_verkehr_bin(stadt):
    """modell/verkehr.bin.gz: Kopf und Abschnitte passen zusammen; Routen der Stichprobe verweisen auf vorhandene Strecken."""
    import gzip
    p = STAEDTE / stadt / 'modell' / 'verkehr.bin.gz'
    if not p.exists(): pytest.skip('kein Export der Verkehrssimulation')
    roh = gzip.decompress(p.read_bytes())
    assert roh[:4] == b'SSV1'
    kl = int(np.frombuffer(roh[4:8], '<u4')[0]); kopf = json.loads(roh[8:8 + kl])
    o = 8 + kl; o += (-o) % 4; f = {}
    for name, typ, n in kopf['abschnitte']:
        a = np.frombuffer(roh, '<' + typ, n, o); f[name] = a; o += a.nbytes; o += (-o) % 4
    assert o == len(roh)
    n = kopf['n']
    assert len(f['geo_off']) == n + 1 and f['geo_off'][-1] * 2 == len(f['geo'])
    assert len(f['b']) == n * 24 and len(f['t']) == n * 24
    if 'l' in f: assert (f['l'] <= f['b']).all()   # Lkw sind Teil aller Einfahrten
    if kopf['m']:
        assert len(f['f_off']) == kopf['m'] + 1 and f['f_off'][-1] == len(f['f_str'])
        assert f['f_str'].max() < n and (np.diff(f['f_ab'].astype(np.int64)) >= 0).all()
    for z in kopf['zaehlstellen']:
        assert len(z['simuliert_h']) == 24


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_busse(stadt):
    """Linienbusse aus dem Fahrplan: Abschnitte zwischen Haltestellen, schwere Fahrzeuge, Abfahrten im Tagesverlauf."""
    d = STAEDTE / stadt / 'daten'
    if not (d / 'busse_pruefung.json').exists(): pytest.skip('Busse nicht gebaut')
    bp = json.load(open(d / 'busse_pruefung.json', encoding='utf8'))
    f = pd.read_parquet(d / 'kfz_bus.parquet')
    if not bp['feeds']:
        assert len(f) == 0; return
    assert bp['fahrten_bus'] > 500 and len(f) > 10 * bp['fahrten_bus'] / 2
    assert (f['lkw'] == 1).all() and (f['art'] == 'bus').all() and (f['von'] != f['nach']).all()
    stunden = np.bincount((f['abfahrt_s'] // 3600).clip(0, 29), minlength=30)
    assert stunden[7] > stunden[2]                      # Morgenspitze statt Nacht
