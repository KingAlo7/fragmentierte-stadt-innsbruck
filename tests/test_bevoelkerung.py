"""Bevölkerungsgrundlagen (Schritt bevoelkerung): Raster und Gemeindezahlen stimmen überein."""
import json
from pathlib import Path
import pyarrow.parquet as pq
import pytest

STAEDTE = Path(__file__).resolve().parent.parent / 'staedte'


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_raster_und_gemeinden(stadt):
    d = STAEDTE / stadt / 'daten'
    g = json.load(open(d / 'bevoelkerung_gemeinden.json', encoding='utf8'))['gemeinden']
    r = pq.read_table(d / 'bevoelkerung_raster.parquet', columns=['gemeinde', 'einwohner']).to_pandas()
    assert set(r.gemeinde) <= set(g) | set(json.load(open(d / 'bevoelkerung_gemeinden.json', encoding='utf8'))['ohne_angaben'])
    je = r.groupby('gemeinde').einwohner.sum()
    for name, x in g.items():
        assert x['einwohner_im_gebiet'] == je.get(name, 0) and x['einwohner_im_gebiet'] <= x['einwohner_raster']
        if x['einwohner'] > 5000:   # Raster und Gemeindezahl aus derselben Erhebung: < 2 % Abweichung (Abnahme Phase B)
            assert abs(x['einwohner_raster'] - x['einwohner']) / x['einwohner'] < 0.02, name
        h = x.get('haushalte')
        if h and all(v is not None for v in h['groessen']):
            assert abs(sum(h['groessen']) - h['anzahl']) / h['anzahl'] < 0.03, name
        if x['land'] == 'AT':
            assert sum(x['alter']['m']) + sum(x['alter']['w']) == x['einwohner']


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_synthese_abnahme(stadt):
    """Abnahme Phase B: synthetische Bevölkerung weicht von Gemeinde- und Rasterzahlen um weniger als 2 % ab."""
    d = STAEDTE / stadt / 'daten'
    pr = json.load(open(d / 'synthese_pruefung.json', encoding='utf8'))
    assert pr['zellen_abweichung'] < 0.02
    assert pr['alter_geschlecht_abweichung'] < 0.02 and pr['groessen_abweichung'] < 0.02
    g = json.load(open(d / 'bevoelkerung_gemeinden.json', encoding='utf8'))['gemeinden']
    p = pq.read_table(d / 'personen.parquet', columns=['haushalt', 'alter', 'geschlecht', 'rolle']).to_pandas()
    h = pq.read_table(d / 'haushalte.parquet', columns=['id', 'gemeinde', 'groesse']).to_pandas()
    je = p.merge(h, left_on='haushalt', right_on='id').groupby('gemeinde').size()
    for name, x in g.items():
        soll = x['einwohner'] * x['einwohner_im_gebiet'] / max(x['einwohner_raster'], 1)
        if soll > 2000: assert abs(je.get(name, 0) - soll) / soll < 0.02, name
    # Haushaltsgröße = Zahl der Personen im Haushalt
    n = p.groupby('haushalt').size()
    assert (h.set_index('id')['groesse'].reindex(n.index) == n).all()
    assert p['alter'].between(0, 100).all() and p['geschlecht'].isin([1, 2]).all()


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_stichproben_bevoelkerung(stadt):
    """Reality check: Wohnungen je Gebäude gegen OSM building:flats; Freiburg Haushaltstypen gegen das Zensus-Gitter."""
    import json
    d = STAEDTE / stadt / 'daten'
    if not (d / 'stichproben_bevoelkerung.json').exists(): pytest.skip('Stichproben nicht gerechnet')
    s = json.load(open(d / 'stichproben_bevoelkerung.json', encoding='utf8'))
    w = s.get('wohnungen_je_gebaeude')
    if w: assert 0.5 < w['median_modell_zu_osm'] < 2 and w['rangkorrelation'] > 0.2
    z = s.get('zensus_zellen')
    if z:
        assert z['typen']['paar_kinder']['korrelation'] > 0.4 and z['typen']['allein']['korrelation'] > 0.4
        assert z['unter_18']['korrelation'] > 0.15
