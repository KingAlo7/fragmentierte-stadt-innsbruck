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
