"""Phase C: Betriebe und Jobvergabe."""
import json
from pathlib import Path
import pyarrow.parquet as pq
import pytest

STAEDTE = Path(__file__).resolve().parent.parent / 'staedte'


@pytest.mark.parametrize('stadt', ['innsbruck', 'salzburg', 'freiburg'])
def test_betriebe_und_arbeit(stadt):
    d = STAEDTE / stadt / 'daten'
    b = pq.read_table(d / 'betriebe.parquet').to_pandas()
    bp = json.load(open(d / 'betriebe_pruefung.json', encoding='utf8'))
    # Summe der Arbeitsplätze je Gemeinde = Vorgabe (AT amtlich, DE geschätzt), ganzzahlig genau
    je = b.groupby('gemeinde')['arbeitsplaetze'].sum()
    for nm, v in bp['gemeinden'].items():
        assert abs(je.get(nm, 0) - v['arbeitsplaetze_ziel']) <= 1, nm
    assert set(b['branche']) <= {'A', 'B-E', 'F', 'G-I', 'J', 'K', 'L', 'M-N', 'O-Q', 'R-U'}
    pa = pq.read_table(d / 'personen_arbeit.parquet').to_pandas()
    assert set(pa['status']) <= {'erwerbstaetig', 'arbeitslos', 'schueler', 'student', 'pension', 'haushalt', 'kindergarten', 'kleinkind'}
    # nur Erwerbstätige haben einen Betrieb, kein Betrieb ist überbelegt
    mit = pa[pa['betrieb'] >= 0]
    assert (mit['status'] == 'erwerbstaetig').all()
    belegt = mit['betrieb'].value_counts()
    cap = b.set_index('id')['arbeitsplaetze']
    assert (belegt <= cap.reindex(belegt.index)).all()
    ap = json.load(open(d / 'arbeit_pruefung.json', encoding='utf8'))
    assert ap['erwerbstaetige_abweichung'] < 0.02
    if 'auspendler_abweichung_pp' in ap: assert ap['auspendler_abweichung_pp'] < 2


def test_betriebsgroessen_plausibel():
    """Größen einzelner Betriebe in Innsbruck: Schulen nach Schulart, große Arbeitgeber nach Geländefläche, keine
    Ausreißer bei Läden und Büros (Rückmeldung: BRG Innsbruck hatte 30 statt rund 100 Beschäftigte)."""
    b = pq.read_table(STAEDTE / 'innsbruck' / 'daten' / 'betriebe.parquet').to_pandas()
    ahs = b[b['typ'] == 'Schule: Gymnasium (AHS)']
    assert len(ahs) >= 5 and ahs['arbeitsplaetze'].min() >= 60
    assert b.loc[b['name'] == 'Bundesrealgymnasium Innsbruck', 'arbeitsplaetze'].min() >= 60
    vs = b[b['typ'] == 'Schule: Volksschule']
    assert vs['arbeitsplaetze'].median() < ahs['arbeitsplaetze'].median()
    assert b.loc[b['name'] == 'Universitätsklinik Innsbruck', 'arbeitsplaetze'].max() >= 3000
    assert b.loc[b['typ'] == 'Supermarkt', 'arbeitsplaetze'].max() <= 150
    assert b.loc[b['typ'] == 'Büro', 'arbeitsplaetze'].max() <= 250
