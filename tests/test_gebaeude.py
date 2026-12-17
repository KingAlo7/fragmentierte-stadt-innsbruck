"""Gebäude: Adressen, Mischnutzung und feine Kategorien (Schritt gebaeude_info) und die Reisezeiten für die App."""
import gzip, json, re, struct, tomllib
from pathlib import Path
import numpy as np, pandas as pd
import pytest

WURZEL = Path(__file__).resolve().parent.parent
STAEDTE = WURZEL / 'staedte'
G = tomllib.load(open(WURZEL / 'stadtsim' / 'vorgaben' / 'gebaeude.toml', 'rb'))


def test_vorgaben():
    """Jede Betriebsart hat eine Gruppe aus der Palette; die Feinmuster für Schulen treffen typische Namen."""
    gruppen = set(G['gruppen'])
    assert len(gruppen) == 8 and 'wohnen' in gruppen
    for typ, (kat, gr) in G['kategorien'].items(): assert gr in gruppen, typ
    for gr in G['branche_gruppe'].values(): assert gr in gruppen
    fein = lambda name: next((k for m, k in G['schulen_fein'] if re.search(m, name, re.I)), None)
    assert fein('HTL Anichstraße') == 'HTL'
    assert fein('Höhere Technische Bundeslehranstalt Innsbruck') == 'HTL'
    assert fein('Volksschule Pradl-Ost') == 'Volksschule'
    assert fein('Mittelschule Reichenau') == 'Mittelschule'
    assert fein('Bundesgymnasium Sillgasse') == 'Gymnasium (AHS)'


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_gebaeude_info(stadt):
    d = STAEDTE / stadt / 'daten'
    if not (d / 'gebaeude_info.parquet').exists(): pytest.skip('gebaeude_info nicht gebaut')
    i = pd.read_parquet(d / 'gebaeude_info.parquet')
    g = pd.read_parquet(d / 'gebaeude.parquet', columns=['id'])
    assert len(i) == len(g) and i['id'].is_unique
    assert i['anteil_wohnen'].between(0, 1).all()
    # Gruppenanteile höchstens 1 (Rest: Nichtwohnfläche ohne bekannten Betrieb), Wohnanteil steht als Gruppe drin
    for s, w in zip(i['gruppen'].head(20000), i['anteil_wohnen'].head(20000)):
        if not s: continue
        t = dict((k, float(v)) for k, v in (x.split(':') for x in s.split(';')))
        assert sum(t.values()) < 1.02
        if len(t) > 1: assert abs(sum(t.values()) - 1) < 0.02
        assert abs(t.get('wohnen', 0) - w) < 0.01
    # Mischnutzung ist sichtbar: Gebäude mit Wohnen und Betrieben
    gemischt = (i['anteil_wohnen'] > 0) & (i['gruppe_nw'] != '')
    assert gemischt.sum() > 500
    # Die meisten Gebäude mit Wohnungen haben eine Adresse oder zumindest eine Straße
    assert (i['adresse'] != '').mean() > 0.8
    assert not i['adresse'].str.contains(r'\d+[,;] ?\d+[-–]\d+').any()   # Hausnummern zu Bereichen zusammengefasst
    if stadt == 'innsbruck':
        assert (i['adresse_quelle'] == 'osm').mean() > 0.35
        n = i['nutzungen'].str.split(' · ').explode()
        for k in ('Volksschule', 'Mittelschule', 'HTL', 'Gymnasium (AHS)', 'Universität', 'Supermarkt'):
            assert (n == k).any(), k


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_reisezeiten_export(stadt):
    f = STAEDTE / stadt / 'modell' / 'reisezeiten.bin.gz'
    if not f.exists(): pytest.skip('Reisezeiten nicht exportiert')
    b = gzip.decompress(f.read_bytes())
    assert b[:4] == b'SSR1'
    n = struct.unpack('<I', b[4:8])[0]; kopf = json.loads(b[8:8 + n])
    z = len(kopf['zellen']); o = 8 + n + (-n) % 4
    assert len(b) == o + len(kopf['modi']) * z * z
    assert len(kopf['quadrate']) == z and all(len(q) == 4 for q in kopf['quadrate'])
    for j, (k, _) in enumerate(kopf['modi']):
        m = np.frombuffer(b, np.uint8, z * z, o + j * z * z).reshape(z, z)
        assert (np.diag(m) <= 5).all()                       # zu sich selbst praktisch 0
        if k == 'fuss': assert ((m < 255).sum(1) > 1).mean() > 0.9   # zu Fuß fast überall eine Nachbarzelle erreichbar
    assert all(0 <= e[4] < z for e in kopf['einrichtungen'])
