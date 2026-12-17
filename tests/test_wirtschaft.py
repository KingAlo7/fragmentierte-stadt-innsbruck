"""Phase E: nationale Wirtschaftsdaten und Wirtschaftskreislauf."""
import json, re
from pathlib import Path
import numpy as np, pandas as pd
import pytest

STAEDTE = Path(__file__).resolve().parent.parent / 'staedte'
NAT = STAEDTE / '_national' / 'AT'


def test_io_tabelle():
    """Input-Output-Tabelle 2021: Kontenidentität je Gut und Größenordnung der Gesamtwerte (Österreich 2021)."""
    io = pd.read_parquet(NAT / 'io_tabelle.parquet').set_index('zeile')
    g = [c for c in io.columns if re.match(r'^\d\d(-\d\d)?$', c)]
    assert len(g) == 78
    pw = io.loc['Produktionswert zu Herstellungspreisen', g]
    iv = io.loc['Summe Intermediärverbrauch / Endnachfrage', g]; ws = io.loc['Summe Wertschöpfung zu Herstellungspreisen', g]
    assert (pw - iv - ws).abs().max() <= 3                     # Rundung der Publikation
    assert (io.loc[g, g].sum() - io.loc['Summe', g]).abs().max() <= 10
    assert 700_000 < pw.sum() < 850_000                          # Mio. EUR
    assert 4.5e6 < io.loc['Beschäftigungsverhältnisse', g].sum() < 5.2e6


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_bilanzen(stadt):
    d = STAEDTE / stadt / 'daten'
    if not (d / 'wirtschaft.json').exists(): pytest.skip('Wirtschaft nicht gebaut')
    w = json.load(open(d / 'wirtschaft.json', encoding='utf8'))
    b = pd.read_parquet(d / 'betriebe_bilanz.parquet')
    # Bilanzgleichung je Betrieb
    rest = b['produktionswert'] - b['vorleistungen'] - b['personal'] - b['abschreibungen'] - b['abgaben'] - b['ueberschuss']
    assert rest.abs().max() <= 3
    assert (b['umsatz'] >= b['produktionswert'] - 1).all() and (b['wareneinsatz'] >= -1).all()
    assert (b['davon_miete'] <= b['vorleistungen'] + 1).all() and (b['vorleistungen_regional'] <= b['vorleistungen'] + 1).all()
    pr = w['pruefung']
    # Branchen ohne Konsumbetriebe folgen der Gesamtrechnung; die vom Konsum bestimmten liegen in der Größenordnung
    for x in ('A', 'B-E', 'F', 'J', 'K', 'L', 'O-Q'):
        assert abs(pr['branchen'][x]['verhaeltnis'] - 1) < 0.02, x
    for c, v in pr['abteilungen'].items():
        if v['arbeitsplaetze'] > 1000: assert 0.15 < v['verhaeltnis'] < 3, c
    assert pr['betriebe_mit_verlust'] < 0.2 * pr['betriebe']
    # Wertschöpfung je Einwohner in der Größenordnung Österreichs (rund 50 000 EUR), Städte als Zentren darüber
    assert 30_000 < w['summe']['wertschoepfung'] / w['einwohner'] < 120_000


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_lieferverkehr(stadt):
    """Lkw-Fahrten aus den Güterströmen: Kennzeichen, Größenordnung, Prüfung an den Lkw-Zählungen getrennt von Pkw."""
    d = STAEDTE / stadt / 'daten'
    if not (d / 'kfz_lkw.parquet').exists(): pytest.skip('Lieferverkehr nicht gebaut')
    f = pd.read_parquet(d / 'kfz_lkw.parquet')
    assert (f['lkw'] == 1).all() and (f['art'] == 'lkw').all() and (f['von'] != f['nach']).all()
    lv = json.load(open(d / 'lieferverkehr_pruefung.json', encoding='utf8'))
    assert 300 < lv['tonnen_je_mio_eur'] < 2000
    ew = json.load(open(d / 'wirtschaft.json', encoding='utf8'))['einwohner']
    assert 0.005 < lv['fahrten'] / ew < 0.2                    # Lkw-Fahrten je Einwohner und Werktag
    vp = json.load(open(d / 'verkehr_pruefung.json', encoding='utf8'))
    if vp.get('lkw', {}).get('pruefstellen'):
        assert vp['lkw']['korrelation'] > 0.5
        assert all('simuliert_lkw' in v for v in vp['vergleich'])


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg'])
def test_stichprobe_hotels_und_kennzahlen(stadt):
    """Reality check (Dezember 2026): Hotels nach Zimmern, Kennzahlen je Beschäftigtem in plausibler Größe."""
    d = STAEDTE / stadt / 'daten'
    if not (d / 'wirtschaft.json').exists(): pytest.skip('Wirtschaft nicht gebaut')
    b = pd.read_parquet(d / 'betriebe.parquet').merge(pd.read_parquet(d / 'betriebe_bilanz.parquet'), on='id')
    if 'zimmer' not in b: pytest.skip('alte Betriebe ohne Zimmer')
    h = b[b['typ'] == 'Hotel']
    assert (h['arbeitsplaetze'] <= h['zimmer'].clip(lower=1) * 1.0 + 2).all()        # nie mehr als ein Beschäftigter je Zimmer
    assert (h['ueberschuss'] < 0).mean() < 0.5                                       # Hotels sind nicht systematisch im Verlust
    w = json.load(open(d / 'wirtschaft.json', encoding='utf8'))
    kz = w['kennzahlen']
    assert 25_000 < kz['55']['personal_je_arbeitsplatz'] < 50_000                    # LSE 2024: 35 800 €
    if '85' in kz: assert 40_000 < kz['85']['personal_je_arbeitsplatz'] < 75_000     # öffentliche Bildung, nicht LSE (private Anbieter)
    for k, v in kz.items():
        assert v['umsatz_je_arbeitsplatz'] >= v['produktionswert_je_arbeitsplatz'] * 0.99, k
    if stadt == 'innsbruck':
        sp = {x['name']: x for x in w.get('stichproben', [])}
        assert sp['Hilton Garden Inn Innsbruck Tivoli']['verhaeltnis']['zimmer'] == 1.0
        uni = sp['Universität Innsbruck']['modell']
        assert 40_000 < uni['personal'] / uni['beschaeftigte'] < 70_000                # real 51 600 € je Kopf
