"""Phase F: Daten zum Wohnungsmarkt und Schritt wohnungsmarkt (Wohnungen, Rechtsverhältnis, Mieten, Preise, Bodenwert)."""
import json
from pathlib import Path
import numpy as np, pandas as pd
import pytest

STAEDTE = Path(__file__).resolve().parent.parent / 'staedte'
NAT = STAEDTE / '_national' / 'AT'


def test_nationale_daten_at():
    bg = pd.read_parquet(NAT / 'immo_baugrund.parquet').set_index('gkz')
    assert 500 < bg.loc['70101', 'eur_m2'] < 3000 and 500 < bg.loc['50101', 'eur_m2'] < 3000   # Innsbruck, Salzburg
    w = pd.read_parquet(NAT / 'immo_wohnungen.parquet')
    assert (w['bezirk'] != '').all() and w['eur_m2'].between(500, 20000).all()
    m = pd.read_parquet(NAT / 'mieten.parquet')
    tirol = m[(m['bundesland'] == 'Tirol') & (m['merkmal'] == 'Insgesamt')].iloc[0]
    assert 6 < tirol['miete_m2'] < 15 and abs(tirol['miete_bk_m2'] - tirol['miete_m2'] - tirol['bk_m2']) < 0.05
    for f in ('rechtsverhaeltnis', 'rechtsverhaeltnis_1_2_whg', 'rechtsverhaeltnis_3_whg', 'bauperiode'):
        r = pd.read_parquet(NAT / f'{f}.parquet').set_index('merkmal')
        anteile = r.loc['Insgesamt'].drop(['gruppe', 'insgesamt_1000']).astype(float)
        assert abs(anteile.sum() - 100) < 0.5, f
    b = pd.read_parquet(NAT / 'binnenwanderung.parquet')
    j = b[b['jahr'] == b['jahr'].max()]
    assert j[(j['von'] == '70101') & (j['nach'] == '70101')]['n'].sum() > 5000


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_wohnungen(stadt):
    d = STAEDTE / stadt / 'daten'
    if not (d / 'wohnungen.parquet').exists(): pytest.skip('Wohnungsmarkt nicht gebaut')
    w = pd.read_parquet(d / 'wohnungen.parquet')
    hh = pd.read_parquet(d / 'haushalte.parquet', columns=['id', 'typ'])
    bew = w[w['haushalt'] >= 0]
    assert bew['haushalt'].is_unique
    assert set(bew['haushalt']) == set(hh.loc[hh['typ'] != 'anstalt', 'id'])          # jeder Haushalt (ohne Heime) hat eine Wohnung
    assert (w['flaeche_m2'] >= 20).all() and w['flaeche_m2'].median() < 150
    assert set(bew['rechtsverhaeltnis']) <= {'hauseigentum', 'wohnungseigentum', 'gemeinde', 'genossenschaft', 'miete', 'sonstige'}
    assert (w.loc[w['haushalt'] < 0, 'rechtsverhaeltnis'] == 'leer').all()
    mieter = bew['rechtsverhaeltnis'].isin(['miete', 'gemeinde', 'genossenschaft'])
    assert bew.loc[mieter, 'miete_m2'].between(2, 40).all() and bew.loc[~mieter, 'miete_m2'].isna().all()
    assert bew.loc[mieter, 'mietdauer'].between(0, 50).all()
    assert w['marktmiete_m2'].between(3, 40).all() and w['preis_m2'].between(800, 25000).all()
    # private Mieter zahlen mehr als Gemeinde- und Genossenschaftsmieter
    mm = bew.groupby('rechtsverhaeltnis')['miete_m2'].mean()
    for t in ('gemeinde', 'genossenschaft'):
        if t in mm: assert mm[t] < mm['miete']
    gk = pd.read_parquet(d / 'gebaeude_markt.parquet')
    assert gk['baujahr'].between(1000, 2026).all() and gk['id'].is_unique
    pr = json.load(open(d / 'wohnungsmarkt.json', encoding='utf8'))
    assert 0 <= pr['leerstand_prozent'] < 30
    if 'bodenwert_gegen_baugrund' in pr:      # Prüfung ohne Anpassung: Größenordnung und Reihenfolge der Gemeinden
        bw = pr['bodenwert_gegen_baugrund']
        assert 0.5 < bw['median_verhaeltnis'] < 2 and bw['rangkorrelation'] > 0.4
    if 'miete_gegen_zensus' in pr:
        assert pr['miete_gegen_zensus']['korrelation'] > 0.2
