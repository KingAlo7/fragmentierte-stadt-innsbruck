"""Regressionstests für die Referenzstadt Innsbruck. Laufen ohne Rohdaten (nur mit staedte/innsbruck/daten)."""
import re, shutil, subprocess, sys
from pathlib import Path
import pytest

W = Path(__file__).resolve().parent.parent


def test_profil_laedt():
    from stadtsim.profil import lade
    P = lade('innsbruck')
    assert P.bbox == (47.170, 11.235, 47.340, 11.545)
    assert P.par['efh_max_m2'] == 260                      # aus _vorgaben.toml
    assert P['verkehr']['einfall_prior']['B171-O'] == 20000  # aus stadt.toml
    assert len(P.zaehl['stelle']) == 20


def test_keine_koordinaten_im_code():
    """Der Code enthält keine Koordinaten des Untersuchungsgebiets mehr (Kommentare und Docstrings ausgenommen)."""
    funde = []
    for f in list((W / 'stadtsim').rglob('*.py')):
        code = re.sub(r'""".*?"""', '', f.read_text(encoding='utf8'), flags=re.S)
        for i, z in enumerate(code.splitlines(), 1):
            z = z.split('#')[0]
            if re.search(r'\b4[67]\.\d{2}|\b11\.[2-5]\d', z) or 'Innsbruck' in z:
                funde.append(f'{f.name}:{i}: {z.strip()[:80]}')
    assert not funde, funde


def test_seite_gleich(tmp_path):
    """Die Karte aus den eingecheckten Daten ist Byte für Byte die eingecheckte index.html."""
    stadt = tmp_path / 'innsbruck'
    shutil.copytree(W / 'staedte' / 'innsbruck', stadt, ignore=shutil.ignore_patterns('roh'))
    t = (stadt / 'stadt.toml').read_text(encoding='utf8').replace('ausgabe = "../../index.html"', 'ausgabe = "index.html"')
    (stadt / 'stadt.toml').write_text(t, encoding='utf8')
    subprocess.run([sys.executable, '-m', 'stadtsim.schritte.seite', str(stadt)], cwd=W, check=True)
    assert (stadt / 'index.html').read_bytes() == (W / 'index.html').read_bytes()


def test_pruefwerte():
    r = subprocess.run([sys.executable, '-m', 'stadtsim', 'pruefen', 'innsbruck'], cwd=W, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
