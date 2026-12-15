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
        assert x['einwohner_raster'] == je.get(name, 0)
        if x['einwohner'] > 5000:   # Raster und Gemeindezahl aus derselben Erhebung: < 2 % Abweichung (Abnahme Phase B)
            assert abs(x['einwohner_raster'] - x['einwohner']) / x['einwohner'] < 0.02, name
        h = x.get('haushalte')
        if h and all(v is not None for v in h['groessen']):
            assert abs(sum(h['groessen']) - h['anzahl']) / h['anzahl'] < 0.03, name
        if x['land'] == 'AT':
            assert sum(x['alter']['m']) + sum(x['alter']['w']) == x['einwohner']
